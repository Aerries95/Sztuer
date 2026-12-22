use super::{Result, parse};
use serde_json::{Value, json};
use std::collections::HashMap;

type Point = (f64, f64);

// The virtual root at n lets us balance a forest like an ordinary sibling group.
pub fn balance(args: Value) -> Result<Value> {
    let (origin, parents): (f64, Vec<Option<usize>>) = parse(args)?;
    let n = parents.len();
    let mut children = vec![vec![]; n + 1];
    for (i, p) in parents.iter().enumerate() {
        children
            .get_mut(p.unwrap_or(n))
            .ok_or("前置节点不存在")?
            .push(i);
    }
    let mut order = vec![n];
    let mut cursor = 0;
    while cursor < order.len() {
        order.extend_from_slice(&children[order[cursor]]);
        cursor += 1;
    }
    if order.len() != n + 1 {
        return Err("思维导图存在循环。".into());
    }
    let mut offsets = vec![0.; n];
    let mut radius = vec![105_f64; n + 1];
    for &i in order.iter().rev() {
        let group = &children[i];
        let mid = group.len() / 2;
        let mut reach = if group.len() % 2 == 1 {
            radius[group[mid]]
        } else {
            0.
        };
        for j in (0..mid).rev() {
            let (a, b) = (group[j], group[group.len() - 1 - j]);
            let r = radius[a].max(radius[b]);
            offsets[a] = -(reach + r);
            offsets[b] = reach + r;
            reach += 2. * r;
        }
        radius[i] = reach.max(105.);
    }
    let mut pos = vec![(origin, 0.); n];
    for &i in &order[1..] {
        let (x, y) = parents[i]
            .map(|p| (pos[p].0 + 280., pos[p].1))
            .unwrap_or((origin, 0.));
        pos[i] = (x, y + offsets[i]);
    }
    Ok(json!(pos))
}

#[derive(Default)]
struct Occupied(HashMap<i64, Vec<Point>>);

impl Occupied {
    fn column(x: f64) -> i64 {
        (x / 227.).floor() as i64
    }
    fn insert(&mut self, p: Point) {
        self.0.entry(Self::column(p.0)).or_default().push(p);
    }
    fn place(&mut self, x: f64, mut y: f64) -> Point {
        if self.0.is_empty() {
            return (x, y);
        }
        let k = Self::column(x);
        let mut nearby: Vec<_> = (k.saturating_sub(1)..=k.saturating_add(1))
            .filter_map(|c| self.0.get(&c))
            .flatten()
            .filter(|(ox, oy)| (ox - x).abs() < 227. && *oy > y - 196.)
            .map(|p| p.1)
            .collect();
        nearby.sort_unstable_by(f64::total_cmp);
        for oy in nearby {
            if oy - y >= 196. {
                break;
            }
            if (oy - y).abs() < 196. {
                y = oy + 196.
            }
        }
        self.insert((x, y));
        (x, y)
    }
}

// Nodes are in topological order. Only one parent determines vertical grouping.
type Node = (Option<usize>, Vec<usize>, Option<Point>);
pub fn arrange(args: Value) -> Result<Value> {
    let (aspect, nodes): (f64, Vec<Node>) = parse(args)?;
    let n = nodes.len();
    let mut occupied = Occupied::default();
    let mut children = vec![vec![]; n + 1];
    let mut depth = vec![0; n];
    let mut owners = vec![n; n];
    for (i, (parent, sources, fixed)) in nodes.iter().enumerate() {
        if let Some(p) = fixed {
            occupied.insert(*p)
        }
        for &s in sources {
            if s >= i {
                return Err("无效的节点顺序。".into());
            }
            if depth[s] + 1 > depth[i] {
                depth[i] = depth[s] + 1;
                owners[i] = s;
            }
        }
        if let Some(p) = parent
            && sources.contains(p)
        {
            owners[i] = *p
        }
        children[owners[i]].push(i);
    }
    let mut heights = vec![180.; n + 1];
    let mut offsets = vec![(0, 0.); n];
    for i in (0..n).rev().chain([n]) {
        let group = &children[i];
        let len = group.len();
        if len == 0 {
            continue;
        }
        if len >= 5
            && group
                .iter()
                .all(|&c| children[c].is_empty() && nodes[c].1.len() <= 1)
        {
            let ideal = (len as f64 * aspect.clamp(0.45, 4.) * 196. / 290.).sqrt() / 1.25;
            let columns = ideal.round_ties_even().clamp(1., 4.) as usize;
            let span = (len.div_ceil(columns) - 1) as f64 * 196.;
            heights[i] = 180. + span;
            for col in 0..columns {
                for (row, &c) in group[col * len / columns..(col + 1) * len / columns]
                    .iter()
                    .enumerate()
                {
                    offsets[c] = (col, row as f64 * 196. - span / 2.);
                }
            }
        } else {
            heights[i] = group.iter().map(|&c| heights[c]).sum::<f64>() + 32. * (len - 1) as f64;
            let mut cursor = -heights[i] / 2.;
            for &c in group {
                offsets[c] = (0, cursor + heights[c] / 2.);
                cursor += heights[c] + 32.;
            }
        }
    }
    let mut pos = vec![(-290., 0.); n + 1];
    for (i, (_, sources, fixed)) in nodes.iter().enumerate() {
        if let Some(p) = fixed {
            pos[i] = *p;
            continue;
        }
        let (col, dy) = offsets[i];
        let (px, py) = pos[owners[i]];
        let x = sources
            .iter()
            .map(|&s| pos[s].0 + 290.)
            .fold(px + (col + 1) as f64 * 290., f64::max);
        pos[i] = occupied.place(x, py + dy);
    }
    pos.pop();
    Ok(json!(pos))
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn forest() {
        let data = balance(json!([0, [1, null, 1, 1]])).unwrap();
        assert_eq!(
            data,
            json!([[280., -210.], [0., 0.], [280., 0.], [280., 210.]])
        );
        assert!(balance(json!([0, [1, 0]])).is_err());
    }
    #[test]
    fn obstacles() {
        let mut space = Occupied::default();
        space.insert((-1., 0.));
        space.insert((0., 160.));
        assert_eq!(space.place(1., 0.), (1., 356.));
        assert_eq!(space.place(228., 0.), (228., 0.));
    }
}
