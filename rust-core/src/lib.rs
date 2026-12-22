//! One owned UTF-8 JSON buffer per request. No references survive the call.
use serde_json::{Value, json};
use std::ffi::{CStr, CString, c_char};
type Result<T> = std::result::Result<T, String>;

fn handle(bytes: &[u8]) -> Result<Value> {
    let (command, args): (String, Value) =
        serde_json::from_slice(bytes).map_err(|e| e.to_string())?;
    match command.as_str() {
        "files" => files::resolve(args),
        "balance" => graph::balance(args),
        "arrange" => graph::arrange(args),
        _ => Err("不支持的计算命令".into()),
    }
}
mod files;
mod graph;

fn parse<T>(value: Value) -> Result<T>
where
    T: serde::de::DeserializeOwned,
{
    serde_json::from_value(value).map_err(|e| e.to_string())
}

/// # Safety
/// Input must be a non-null NUL-terminated buffer valid for the duration of the call.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn sztuer_v1(input: *const c_char) -> *mut c_char {
    std::panic::catch_unwind(|| {
        let bytes = unsafe { CStr::from_ptr(input) }.to_bytes();
        let result = match handle(bytes) {
            Ok(value) => Value::Array(vec![Value::Null, value]),
            Err(message) => json!([message, null]),
        };
        CString::new(result.to_string()).unwrap().into_raw()
    })
    .unwrap_or(std::ptr::null_mut())
}

/// # Safety
/// Only pass pointers returned by sztuer_v1, exactly once.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn sztuer_free(ptr: *mut c_char) {
    if !ptr.is_null() {
        drop(unsafe { CString::from_raw(ptr) });
    }
}
