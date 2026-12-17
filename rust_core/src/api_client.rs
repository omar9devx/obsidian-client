//! Native Concurrent Modrinth & Mojang API Client in Rust.

use serde_json::{json, Value};
use std::sync::{Arc, Mutex};
use std::thread;
use std::time::Duration;

fn http_get_json(url: &str, timeout_ms: u64) -> Result<Value, String> {
    let agent = ureq::AgentBuilder::new()
        .timeout_connect(Duration::from_millis(timeout_ms.min(8000)))
        .timeout_read(Duration::from_millis(timeout_ms))
        .user_agent("ObsidianClient/2.4.0 (Rust Native Core)")
        .build();
    let resp = agent
        .get(url)
        .call()
        .map_err(|e| format!("HTTP error: {}", e))?;
    let body = resp
        .into_string()
        .map_err(|e| format!("Body read error: {}", e))?;
    serde_json::from_str(&body).map_err(|e| format!("JSON parse error: {}", e))
}

fn url_encode_simple(s: &str) -> String {
    let mut out = String::with_capacity(s.len() * 2);
    for b in s.bytes() {
        match b {
            b'A'..=b'Z' | b'a'..=b'z' | b'0'..=b'9' | b'-' | b'_' | b'.' | b'~' => {
                out.push(b as char);
            }
            b' ' => out.push_str("%20"),
            _ => out.push_str(&format!("%{:02X}", b)),
        }
    }
    out
}

pub fn cmd_modrinth_search(args: &[String]) {
    let query = args.first().map(|s| s.as_str()).unwrap_or("");
    let project_type = args.get(1).map(|s| s.as_str()).unwrap_or("mod");
    let limit = args.get(2).and_then(|s| s.parse::<u32>().ok()).unwrap_or(20).clamp(1, 50);
    let facets = format!("[[\"project_type:{}\"]]", project_type);
    let url = format!(
        "https://api.modrinth.com/v2/search?query={}&facets={}&limit={}",
        url_encode_simple(query),
        url_encode_simple(&facets),
        limit
    );
    match http_get_json(&url, 12000) {
        Ok(val) => println!("{}", json!({ "ok": true, "data": val })),
        Err(e) => println!("{}", json!({ "ok": false, "error": e })),
    }
}

pub fn cmd_modrinth_resolve_batch(args: &[String]) {
    if args.len() < 3 {
        eprintln!("Usage: modrinth-resolve-batch <mc_version> <loader> <slugs_json_array>");
        std::process::exit(1);
    }
    let mc_ver = args[0].clone();
    let loader = args[1].to_lowercase();
    let slugs: Vec<String> = match serde_json::from_str(&args[2]) {
        Ok(v) => v,
        Err(_) => {
            println!("{}", json!({ "ok": false, "resolved": [] }));
            return;
        }
    };

    let queue = Arc::new(Mutex::new(slugs));
    let results: Arc<Mutex<Vec<Value>>> = Arc::new(Mutex::new(Vec::new()));
    let workers = 6usize;
    let mut handles = Vec::with_capacity(workers);

    for _ in 0..workers {
        let q = Arc::clone(&queue);
        let res = Arc::clone(&results);
        let mv = mc_ver.clone();
        let ld = loader.clone();
        handles.push(thread::spawn(move || loop {
            let slug = {
                let mut guard = match q.lock() {
                    Ok(g) => g,
                    Err(_) => break,
                };
                match guard.pop() {
                    Some(s) => s,
                    None => break,
                }
            };
            let url = format!(
                "https://api.modrinth.com/v2/project/{}/version?game_versions=%5B%22{}%22%5D&loaders=%5B%22{}%22%5D",
                url_encode_simple(&slug),
                url_encode_simple(&mv),
                url_encode_simple(&ld)
            );
            if let Ok(Value::Array(versions)) = http_get_json(&url, 10000) {
                if let Some(first) = versions.first() {
                    if let Some(files) = first.get("files").and_then(|f| f.as_array()) {
                        let primary = files
                            .iter()
                            .find(|f| f.get("primary").and_then(|p| p.as_bool()).unwrap_or(false))
                            .or_else(|| files.first());
                        if let Some(file_obj) = primary {
                            let entry = json!({
                                "slug": slug,
                                "version_number": first.get("version_number").and_then(|v| v.as_str()).unwrap_or(""),
                                "filename": file_obj.get("filename").and_then(|v| v.as_str()).unwrap_or(""),
                                "url": file_obj.get("url").and_then(|v| v.as_str()).unwrap_or(""),
                                "sha1": file_obj.get("hashes").and_then(|h| h.get("sha1")).and_then(|v| v.as_str()).unwrap_or(""),
                                "size": file_obj.get("size").and_then(|v| v.as_u64()).unwrap_or(0)
                            });
                            if let Ok(mut rg) = res.lock() {
                                rg.push(entry);
                            }
                        }
                    }
                }
            }
        }));
    }

    for h in handles {
        let _ = h.join();
    }

    let final_list = results.lock().map(|g| g.clone()).unwrap_or_default();
    println!("{}", json!({ "ok": true, "count": final_list.len(), "resolved": final_list }));
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_url_encode_simple() {
        assert_eq!(url_encode_simple("sodium extra"), "sodium%20extra");
        assert_eq!(url_encode_simple("1.21.4"), "1.21.4");
    }
}
