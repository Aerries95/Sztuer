use super::{Result, parse};
use serde_json::{Value, json};
use std::collections::HashMap;
use std::fs::Metadata;
use std::os::windows::fs::MetadataExt;
use std::path::Path;

// Siblings are consecutive in breadth-first order. Windows includes file attributes,
// size and timestamps in the directory listing. Reuse them for the entire group.
#[derive(Default)]
struct Directory {
    current: Option<Option<usize>>,
    metadata: HashMap<std::ffi::OsString, Metadata>,
}

impl Directory {
    fn load(&mut self, root: &Path, parent: Option<usize>, entries: &[Entry]) {
        if self.current == Some(parent) {
            return;
        }
        self.current = Some(parent);
        self.metadata.clear();
        let dir = parent
            .map(|p| root.join(&entries[p].0))
            .unwrap_or_else(|| root.to_path_buf());
        if let Ok(list) = std::fs::read_dir(dir) {
            for item in list.flatten() {
                if let Ok(info) = item.metadata() {
                    self.metadata.insert(item.file_name(), info);
                }
            }
        }
    }
}

// Parent index, name, recycle flag, soft hidden, cached Windows hidden bit.
type Row = (Option<usize>, String, bool, bool, bool);
type Entry = (String, bool, bool, bool, Option<u64>, Option<String>);

fn component(name: &str) -> bool {
    !name.is_empty() && !name.contains(['/', '\\', ':', '\0']) && !name.ends_with(['.', ' '])
}

pub fn resolve(args: Value) -> Result<Value> {
    let (root, mode, rows): (String, String, Vec<Row>) = parse(args)?;
    let mut children = vec![vec![]; rows.len()];
    let mut order = Vec::new();
    for (i, (parent, name, ..)) in rows.iter().enumerate() {
        if !component(name) {
            return Err("无效的文件名，请刷新项目。".into());
        }
        if let Some(p) = *parent {
            children.get_mut(p).ok_or("缺少上级文件夹")?.push(i);
        } else {
            order.push(i)
        }
    }
    let mut entries = vec![Entry::default(); rows.len()];
    let mut output = vec![Value::Null; rows.len()];
    let mut cursor = 0;
    let mut directory = Directory::default();
    while cursor < order.len() {
        let i = order[cursor];
        cursor += 1;
        order.extend_from_slice(&children[i]);
        let (parent, name, trash, soft, cached) = &rows[i];
        let mut path = String::new();
        let mut removed = *trash;
        let mut hidden = *soft;
        if let Some(p) = *parent {
            let base = &entries[p];
            removed |= base.1;
            hidden |= base.2;
            if !removed {
                path.push_str(&base.0);
                path.push('/');
            }
        }
        path.push_str(name);
        let mut system = !removed && *cached;
        let (mut size, mut modified) = (None, None);
        if !removed && !root.is_empty() {
            let root = Path::new(&root);
            directory.load(root, *parent, &entries);
            let info = directory
                .metadata
                .remove(std::ffi::OsStr::new(name))
                .map(Ok)
                .unwrap_or_else(|| std::fs::symlink_metadata(root.join(&path)));
            match info {
                Ok(info) => {
                    let attr = info.file_attributes();
                    if attr & 0x400 != 0 {
                        return Err(format!("请刷新项目以跳过重解析点 {path}"));
                    }
                    system = attr & 2 != 0;
                    size = Some(info.file_size());
                    let nanos = (info.last_write_time() as i128 - 116444736000000000) * 100;
                    modified = Some(nanos.to_string());
                }
                Err(e) if e.kind() == std::io::ErrorKind::NotFound => {}
                Err(e) => return Err(format!("{path} · {e}")),
            }
        }
        hidden |= system;
        entries[i] = (path, removed, hidden, system, size, modified);
        if mode == "state" || (!removed && (mode == "all" || (mode == "hidden") == hidden)) {
            output[i] = json!(entries[i]);
        }
    }
    if cursor != rows.len() {
        return Err("文件夹层级存在循环。".into());
    }
    Ok(Value::Array(output))
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn inheritance() {
        let rows = json!([
            [1, "图纸", false, false, false],
            [null, "项目", false, false, true],
            [0, "旧版", true, false, false]
        ]);
        let data = resolve(json!(["", "hidden", rows])).unwrap();
        assert_eq!(data[0][0], "项目/图纸");
        assert!(data[2].is_null());
        assert_eq!(
            resolve(json!(["", "visible", rows])).unwrap(),
            json!([null, null, null])
        );
    }
    #[test]
    fn invalid() {
        for r in [
            json!([0, "cycle", false, false, false]),
            json!([null, "..", false, false, false]),
            json!([2, "orphan", false, false, false]),
        ] {
            assert!(resolve(json!(["", "state", [r]])).is_err());
        }
    }
}
