use base64::Engine as _;
use serde::{Deserialize, Serialize};
use sha1::{Digest, Sha1};
use sha2::Sha256;
use std::collections::HashMap;
use std::env;
use std::fs::{self, File};
use std::io::{self, Read, Seek, SeekFrom, Write};
use std::net::{TcpStream, ToSocketAddrs};
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicBool, AtomicU64, AtomicUsize, Ordering};
use std::sync::{Arc, Mutex};
use std::thread;
use std::time::{Duration, Instant};

#[derive(Deserialize, Clone)]
struct DownloadItem {
    url: String,
    dest: String,
    #[serde(default)]
    sha1: Option<String>,
    #[serde(default)]
    size: Option<u64>,
    #[serde(default)]
    fallback_urls: Vec<String>,
}

#[derive(Serialize)]
struct ProgressEvent<'a> {
    #[serde(rename = "type")]
    ev_type: &'a str,
    completed: usize,
    total: usize,
    bytes: u64,
    speed_bps: u64,
    active_workers: usize,
    failed: usize,
}

#[derive(Serialize)]
struct ServerPingResult {
    address: String,
    online: bool,
    latency_ms: Option<u64>,
    players_online: Option<i64>,
    players_max: Option<i64>,
    favicon: String,
}

#[derive(Serialize)]
struct JarModInfo {
    filename: String,
    name: String,
    display_name: String,
    version: String,
    description: String,
    icon_data: String,
    enabled: bool,
    size_kb: f64,
}

fn sha1_hex(path: &Path) -> io::Result<String> {
    let mut file = File::open(path)?;
    let mut hasher = Sha1::new();
    let mut buf = [0u8; 65536];
    loop {
        let n = file.read(&mut buf)?;
        if n == 0 {
            break;
        }
        hasher.update(&buf[..n]);
    }
    let digest = hasher.finalize();
    Ok(digest.iter().map(|b| format!("{:02x}", b)).collect())
}

fn is_cancelled(flag: &AtomicBool, cancel_file: &Option<PathBuf>) -> bool {
    if flag.load(Ordering::Relaxed) {
        return true;
    }
    if let Some(cf) = cancel_file {
        if cf.exists() {
            flag.store(true, Ordering::Relaxed);
            return true;
        }
    }
    false
}

fn download_one(
    agent: &ureq::Agent,
    item: &DownloadItem,
    bytes_counter: &AtomicU64,
    cancel_flag: &AtomicBool,
    cancel_file: &Option<PathBuf>,
) -> Result<(), String> {
    if is_cancelled(cancel_flag, cancel_file) {
        return Err("cancelled".to_string());
    }
    let dest = Path::new(&item.dest);
    if dest.exists() {
        if let Some(expected) = item.sha1.as_ref().filter(|s| !s.is_empty()) {
            if let Ok(actual) = sha1_hex(dest) {
                if actual.eq_ignore_ascii_case(expected) {
                    if let Ok(md) = fs::metadata(dest) {
                        bytes_counter.fetch_add(md.len(), Ordering::Relaxed);
                    }
                    return Ok(());
                }
            }
        } else if let Some(sz) = item.size {
            if let Ok(md) = fs::metadata(dest) {
                if md.len() == sz && sz > 0 {
                    bytes_counter.fetch_add(sz, Ordering::Relaxed);
                    return Ok(());
                }
            }
        }
    }

    if let Some(parent) = dest.parent() {
        let _ = fs::create_dir_all(parent);
    }

    let part_path = PathBuf::from(format!("{}.part", item.dest));
    let mut last_err = String::new();
    let mut urls: Vec<&str> = Vec::with_capacity(1 + item.fallback_urls.len());
    urls.push(item.url.as_str());
    for fb in &item.fallback_urls {
        if !fb.is_empty() && !urls.contains(&fb.as_str()) {
            urls.push(fb.as_str());
        }
    }

    for (u_idx, target_url) in urls.iter().enumerate() {
      for attempt in 0..2 {
        if is_cancelled(cancel_flag, cancel_file) {
            let _ = fs::remove_file(&part_path);
            return Err("cancelled".to_string());
        }
        match agent.get(target_url).call() {
            Ok(resp) => {
                let mut reader = resp.into_reader();
                let mut out = File::create(&part_path).map_err(|e| e.to_string())?;
                let mut hasher = Sha1::new();
                let mut buf = vec![0u8; 262144]; // 256 KB high-throughput buffer
                let mut read_ok = true;
                loop {
                    if is_cancelled(cancel_flag, cancel_file) {
                        drop(out);
                        let _ = fs::remove_file(&part_path);
                        return Err("cancelled".to_string());
                    }
                    match reader.read(&mut buf) {
                        Ok(0) => break,
                        Ok(n) => {
                            out.write_all(&buf[..n]).map_err(|e| e.to_string())?;
                            hasher.update(&buf[..n]);
                            bytes_counter.fetch_add(n as u64, Ordering::Relaxed);
                        }
                        Err(e) => {
                            last_err = e.to_string();
                            read_ok = false;
                            break;
                        }
                    }
                }
                if !read_ok {
                    let _ = fs::remove_file(&part_path);
                    continue;
                }
                let _ = out.flush();
                drop(out);

                if let Some(expected) = item.sha1.as_ref().filter(|s| !s.is_empty()) {
                    let actual: String = hasher.finalize().iter().map(|b| format!("{:02x}", b)).collect();
                    if !actual.eq_ignore_ascii_case(expected) {
                        let _ = fs::remove_file(&part_path);
                        last_err = format!("sha1 mismatch for {}", item.url);
                        continue;
                    }
                }

                fs::rename(&part_path, dest).map_err(|e| e.to_string())?;
                return Ok(());
            }
            Err(e) => {
                last_err = format!("{} ({})", e, target_url);
                if attempt == 0 && u_idx == 0 {
                    thread::sleep(Duration::from_millis(200));
                }
            }
        }
      }
    }

    let _ = fs::remove_file(&part_path);
    Err(last_err)
}

fn cmd_download_batch(args: &[String]) {
    let mut workers: usize = 8;
    let mut manifest_path = String::new();
    let mut cancel_file: Option<PathBuf> = None;

    let mut i = 0;
    while i < args.len() {
        match args[i].as_str() {
            "--workers" if i + 1 < args.len() => {
                workers = args[i + 1].parse::<usize>().unwrap_or(8).clamp(1, 32);
                i += 2;
            }
            "--manifest" if i + 1 < args.len() => {
                manifest_path = args[i + 1].clone();
                i += 2;
            }
            "--cancel-file" if i + 1 < args.len() => {
                cancel_file = Some(PathBuf::from(&args[i + 1]));
                i += 2;
            }
            _ => i += 1,
        }
    }

    let raw = match fs::read_to_string(&manifest_path) {
        Ok(s) => s,
        Err(e) => {
            eprintln!("Failed to read manifest: {}", e);
            std::process::exit(2);
        }
    };
    let items: Vec<DownloadItem> = match serde_json::from_str(&raw) {
        Ok(v) => v,
        Err(e) => {
            eprintln!("Invalid manifest JSON: {}", e);
            std::process::exit(2);
        }
    };

    let total = items.len();
    if total == 0 {
        let ev = ProgressEvent {
            ev_type: "done",
            completed: 0,
            total: 0,
            bytes: 0,
            speed_bps: 0,
            active_workers: 0,
            failed: 0,
        };
        println!("{}", serde_json::to_string(&ev).unwrap());
        return;
    }

    let items = Arc::new(items);
    let next_idx = Arc::new(AtomicUsize::new(0));
    let completed = Arc::new(AtomicUsize::new(0));
    let failed = Arc::new(AtomicUsize::new(0));
    let bytes = Arc::new(AtomicU64::new(0));
    let cancel_flag = Arc::new(AtomicBool::new(false));
    let cancel_file = Arc::new(cancel_file);
    let active_workers = workers.min(total);

    let agent = Arc::new(
        ureq::AgentBuilder::new()
            .timeout_connect(Duration::from_secs(10))
            .timeout_read(Duration::from_secs(30))
            .max_idle_connections(active_workers * 2)
            .max_idle_connections_per_host(active_workers)
            .user_agent("ObsidianClient-RustCore/2.1.0")
            .build(),
    );

    let started = Instant::now();
    let done_flag = Arc::new(AtomicBool::new(false));

    // Reporter thread emitting real-time JSON lines every 150ms
    let rep_done = Arc::clone(&done_flag);
    let rep_completed = Arc::clone(&completed);
    let rep_failed = Arc::clone(&failed);
    let rep_bytes = Arc::clone(&bytes);
    let rep_cancel = Arc::clone(&cancel_flag);
    let rep_cf = Arc::clone(&cancel_file);
    let reporter = thread::spawn(move || {
        while !rep_done.load(Ordering::Relaxed) {
            is_cancelled(&rep_cancel, &rep_cf);
            let elapsed = started.elapsed().as_secs_f64().max(0.05);
            let b = rep_bytes.load(Ordering::Relaxed);
            let ev = ProgressEvent {
                ev_type: "progress",
                completed: rep_completed.load(Ordering::Relaxed),
                total,
                bytes: b,
                speed_bps: (b as f64 / elapsed) as u64,
                active_workers,
                failed: rep_failed.load(Ordering::Relaxed),
            };
            if let Ok(line) = serde_json::to_string(&ev) {
                println!("{}", line);
                let _ = io::stdout().flush();
            }
            thread::sleep(Duration::from_millis(150));
        }
    });

    let mut handles = Vec::with_capacity(active_workers);
    for _ in 0..active_workers {
        let items = Arc::clone(&items);
        let next_idx = Arc::clone(&next_idx);
        let completed = Arc::clone(&completed);
        let failed = Arc::clone(&failed);
        let bytes = Arc::clone(&bytes);
        let cancel_flag = Arc::clone(&cancel_flag);
        let cancel_file = Arc::clone(&cancel_file);
        let agent = Arc::clone(&agent);
        handles.push(thread::spawn(move || loop {
            if is_cancelled(&cancel_flag, &cancel_file) {
                break;
            }
            let idx = next_idx.fetch_add(1, Ordering::Relaxed);
            if idx >= items.len() {
                break;
            }
            match download_one(&agent, &items[idx], &bytes, &cancel_flag, &cancel_file) {
                Ok(()) => {
                    completed.fetch_add(1, Ordering::Relaxed);
                }
                Err(e) if e == "cancelled" => break,
                Err(_) => {
                    failed.fetch_add(1, Ordering::Relaxed);
                }
            }
        }));
    }

    for h in handles {
        let _ = h.join();
    }
    done_flag.store(true, Ordering::Relaxed);
    let _ = reporter.join();

    let elapsed = started.elapsed().as_secs_f64().max(0.05);
    let b = bytes.load(Ordering::Relaxed);
    let ev = ProgressEvent {
        ev_type: if cancel_flag.load(Ordering::Relaxed) { "cancelled" } else { "done" },
        completed: completed.load(Ordering::Relaxed),
        total,
        bytes: b,
        speed_bps: (b as f64 / elapsed) as u64,
        active_workers,
        failed: failed.load(Ordering::Relaxed),
    };
    println!("{}", serde_json::to_string(&ev).unwrap());
    let _ = io::stdout().flush();
}

fn pack_varint(mut val: i32) -> Vec<u8> {
    let mut out = Vec::new();
    loop {
        let mut b = (val & 0x7F) as u8;
        val = ((val as u32) >> 7) as i32;
        if val != 0 {
            b |= 0x80;
        }
        out.push(b);
        if val == 0 {
            break;
        }
    }
    out
}

fn read_varint(stream: &mut TcpStream) -> io::Result<i32> {
    let mut num_read = 0;
    let mut result = 0i32;
    let mut byte = [0u8; 1];
    loop {
        stream.read_exact(&mut byte)?;
        result |= ((byte[0] & 0x7F) as i32) << (7 * num_read);
        num_read += 1;
        if num_read > 5 {
            return Err(io::Error::new(io::ErrorKind::InvalidData, "VarInt too big"));
        }
        if (byte[0] & 0x80) == 0 {
            return Ok(result);
        }
    }
}

fn parse_server_host_port(raw: &str) -> Option<(String, u16)> {
    let s = raw.trim();
    if s.is_empty() {
        return None;
    }
    let (host, port): (String, u16) = if s.starts_with('[') {
        let end = s.find(']')?;
        let h = s[1..end].trim().to_string();
        let rest = s[end + 1..].trim();
        let p = if rest.is_empty() {
            25565
        } else if let Some(ps) = rest.strip_prefix(':') {
            ps.parse::<u16>().ok()?
        } else {
            return None;
        };
        (h, p)
    } else if s.matches(':').count() == 1 {
        let (h, ps) = s.rsplit_once(':')?;
        (h.trim().to_string(), ps.parse::<u16>().ok()?)
    } else {
        (s.to_string(), 25565)
    };
    if host.is_empty() || port == 0 {
        return None;
    }
    Some((host, port))
}

fn is_safe_png_favicon(fav: &str) -> bool {
    if fav.len() > 65536 {
        return false;
    }
    let Some(b64) = fav.strip_prefix("data:image/png;base64,") else {
        return false;
    };
    !b64.is_empty()
        && b64
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || matches!(b, b'+' | b'/' | b'=' | b'\r' | b'\n'))
}

fn ping_one_server(address: &str, timeout_ms: u64) -> ServerPingResult {
    let raw = address.trim().to_string();
    let (host, port) = match parse_server_host_port(&raw) {
        Some(hp) => hp,
        None => {
            return ServerPingResult {
                address: raw,
                online: false,
                latency_ms: None,
                players_online: None,
                players_max: None,
                favicon: String::new(),
            };
        }
    };
    let timeout = Duration::from_millis(timeout_ms);
    let t0 = Instant::now();
    let addr = match (host.as_str(), port).to_socket_addrs().ok().and_then(|mut it| it.next()) {
        Some(a) => a,
        None => {
            return ServerPingResult {
                address: raw,
                online: false,
                latency_ms: None,
                players_online: None,
                players_max: None,
                favicon: String::new(),
            };
        }
    };
    let mut stream = match TcpStream::connect_timeout(&addr, timeout) {
        Ok(s) => s,
        Err(_) => {
            return ServerPingResult {
                address: raw,
                online: false,
                latency_ms: None,
                players_online: None,
                players_max: None,
                favicon: String::new(),
            };
        }
    };
    let ms = t0.elapsed().as_millis().max(1) as u64;
    let mut res = ServerPingResult {
        address: raw,
        online: true,
        latency_ms: Some(ms),
        players_online: None,
        players_max: None,
        favicon: String::new(),
    };

    let _ = stream.set_read_timeout(Some(timeout.min(Duration::from_millis(1600))));
    let _ = stream.set_write_timeout(Some(timeout.min(Duration::from_millis(1600))));

    let mut hs = Vec::new();
    hs.push(0x00);
    hs.extend_from_slice(&pack_varint(767));
    hs.extend_from_slice(&pack_varint(host.len() as i32));
    hs.extend_from_slice(host.as_bytes());
    hs.extend_from_slice(&port.to_be_bytes());
    hs.push(0x01);

    let mut pkt = pack_varint(hs.len() as i32);
    pkt.extend_from_slice(&hs);
    pkt.extend_from_slice(&[0x01, 0x00]);

    if stream.write_all(&pkt).is_ok() {
        if read_varint(&mut stream).is_ok() {
            if let Ok(0) = read_varint(&mut stream) {
                if let Ok(json_len) = read_varint(&mut stream) {
                    if (2..=262144).contains(&json_len) {
                        let mut payload = vec![0u8; json_len as usize];
                        if stream.read_exact(&mut payload).is_ok() {
                            if let Ok(val) = serde_json::from_slice::<serde_json::Value>(&payload) {
                                if let Some(pl) = val.get("players") {
                                    res.players_online = pl.get("online").and_then(|v| v.as_i64());
                                    res.players_max = pl.get("max").and_then(|v| v.as_i64());
                                }
                                if let Some(fav) = val.get("favicon").and_then(|v| v.as_str()) {
                                    if is_safe_png_favicon(fav) {
                                        res.favicon = fav.replace(['\r', '\n'], "");
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
    }
    res
}

fn cmd_ping_servers(args: &[String]) {
    let mut timeout_ms: u64 = 2000;
    let mut addrs: Vec<String> = Vec::new();
    let mut i = 0;
    while i < args.len() {
        if args[i] == "--timeout-ms" && i + 1 < args.len() {
            timeout_ms = args[i + 1].parse::<u64>().unwrap_or(2000).clamp(300, 10000);
            i += 2;
        } else {
            addrs.push(args[i].clone());
            i += 1;
        }
    }
    let results = Arc::new(Mutex::new(HashMap::<String, ServerPingResult>::new()));
    let mut handles = Vec::new();
    for addr in addrs {
        let map = Arc::clone(&results);
        handles.push(thread::spawn(move || {
            let r = ping_one_server(&addr, timeout_ms);
            if let Ok(mut g) = map.lock() {
                g.insert(addr, r);
            }
        }));
    }
    for h in handles {
        let _ = h.join();
    }
    let final_map = results.lock().unwrap();
    println!("{}", serde_json::to_string(&*final_map).unwrap());
}

fn extract_toml_field(txt: &str, key: &str) -> Option<String> {
    for line in txt.lines() {
        let trimmed = line.trim();
        if let Some(rest) = trimmed.strip_prefix(key) {
            let rest = rest.trim_start();
            if let Some(after_eq) = rest.strip_prefix('=') {
                let val = after_eq.trim();
                if val.starts_with('"') && val.len() >= 2 {
                    if let Some(end) = val[1..].find('"') {
                        return Some(val[1..1 + end].trim().to_string());
                    }
                }
            }
        }
    }
    None
}

fn scan_one_jar(path: &Path) -> Option<JarModInfo> {
    let fname = path.file_name()?.to_string_lossy().to_string();
    let low = fname.to_lowercase();
    let (enabled, fallback) = if low.ends_with(".jar") {
        (true, fname[..fname.len() - 4].to_string())
    } else if low.ends_with(".jar.disabled") {
        (false, fname[..fname.len() - 13].to_string())
    } else {
        return None;
    };
    let size_kb = fs::metadata(path).map(|m| (m.len() as f64 / 1024.0 * 10.0).round() / 10.0).unwrap_or(0.0);
    let mut name = fallback.clone();
    let mut version = String::new();
    let mut description = String::new();
    let mut icon_data = String::new();
    let mut icon_candidates: Vec<String> = Vec::new();

    if let Ok(file) = File::open(path) {
        if let Ok(mut archive) = zip::ZipArchive::new(file) {
            if let Ok(mut f) = archive.by_name("fabric.mod.json") {
                let mut txt = String::new();
                if f.read_to_string(&mut txt).is_ok() {
                    if let Ok(v) = serde_json::from_str::<serde_json::Value>(&txt) {
                        if let Some(s) = v.get("name").and_then(|x| x.as_str()) {
                            if !s.trim().is_empty() {
                                name = s.trim().to_string();
                            }
                        }
                        if let Some(s) = v.get("version").and_then(|x| x.as_str()) {
                            version = s.trim().to_string();
                        }
                        if let Some(s) = v.get("description").and_then(|x| x.as_str()) {
                            description = s.trim().chars().take(140).collect();
                        }
                        if let Some(ic) = v.get("icon") {
                            if let Some(s) = ic.as_str() {
                                icon_candidates.push(s.trim().trim_start_matches('/').to_string());
                            } else if let Some(obj) = ic.as_object() {
                                for (_, val) in obj {
                                    if let Some(s) = val.as_str() {
                                        icon_candidates.push(s.trim().trim_start_matches('/').to_string());
                                    }
                                }
                            }
                        }
                    }
                }
            }
            if name == fallback {
                if let Ok(mut f) = archive.by_name("quilt.mod.json") {
                    let mut txt = String::new();
                    if f.read_to_string(&mut txt).is_ok() {
                        if let Ok(v) = serde_json::from_str::<serde_json::Value>(&txt) {
                            if let Some(ql) = v.get("quilt_loader") {
                                if let Some(s) = ql.get("version").and_then(|x| x.as_str()) {
                                    version = s.trim().to_string();
                                }
                                if let Some(md) = ql.get("metadata") {
                                    if let Some(s) = md.get("name").and_then(|x| x.as_str()) {
                                        if !s.trim().is_empty() {
                                            name = s.trim().to_string();
                                        }
                                    }
                                    if let Some(s) = md.get("icon").and_then(|x| x.as_str()) {
                                        icon_candidates.push(s.trim().trim_start_matches('/').to_string());
                                    }
                                }
                            }
                        }
                    }
                }
            }
            if name == fallback {
                for toml_name in ["META-INF/neoforge.mods.toml", "META-INF/mods.toml"] {
                    if let Ok(mut f) = archive.by_name(toml_name) {
                        let mut txt = String::new();
                        if f.read_to_string(&mut txt).is_ok() {
                            if let Some(s) = extract_toml_field(&txt, "displayName") {
                                if !s.is_empty() {
                                    name = s;
                                }
                            }
                            if let Some(s) = extract_toml_field(&txt, "version") {
                                if !s.contains("${") {
                                    version = s;
                                }
                            }
                            if let Some(s) = extract_toml_field(&txt, "logoFile") {
                                if !s.is_empty() {
                                    icon_candidates.push(s.trim_start_matches('/').to_string());
                                }
                            }
                        }
                        break;
                    }
                }
            }
            for extra in ["icon.png", "logo.png", "pack.png"] {
                icon_candidates.push(extra.to_string());
            }
            for cand in icon_candidates {
                if let Ok(mut f) = archive.by_name(&cand) {
                    let mut raw = Vec::new();
                    if f.read_to_end(&mut raw).is_ok() && (64..=131072).contains(&raw.len()) {
                        let mime = if cand.ends_with(".jpg") || cand.ends_with(".jpeg") {
                            "image/jpeg"
                        } else if cand.ends_with(".webp") {
                            "image/webp"
                        } else {
                            "image/png"
                        };
                        let b64 = base64::engine::general_purpose::STANDARD.encode(&raw);
                        icon_data = format!("data:{};base64,{}", mime, b64);
                        break;
                    }
                }
            }
        }
    }

    Some(JarModInfo {
        filename: fname,
        display_name: name.clone(),
        name,
        version,
        description,
        icon_data,
        enabled,
        size_kb,
    })
}

fn cmd_scan_mods(args: &[String]) {
    let dir = match args.first() {
        Some(d) => PathBuf::from(d),
        None => {
            println!("[]");
            return;
        }
    };
    let entries: Vec<PathBuf> = fs::read_dir(&dir)
        .map(|rd| rd.filter_map(|e| e.ok().map(|x| x.path())).filter(|p| p.is_file()).collect())
        .unwrap_or_default();

    let mut items: Vec<JarModInfo> = entries.iter().filter_map(|p| scan_one_jar(p)).collect();
    items.sort_by(|a, b| a.filename.to_lowercase().cmp(&b.filename.to_lowercase()));
    println!("{}", serde_json::to_string(&items).unwrap());
}


fn cmd_verify_files(args: &[String]) {
    let mut manifest_path = String::new();
    let mut workers: usize = 8;
    let mut i = 0;
    while i < args.len() {
        match args[i].as_str() {
            "--manifest" if i + 1 < args.len() => {
                manifest_path = args[i + 1].clone();
                i += 2;
            }
            "--workers" if i + 1 < args.len() => {
                workers = args[i + 1].parse::<usize>().unwrap_or(8).clamp(1, 32);
                i += 2;
            }
            _ => i += 1,
        }
    }
    let raw = match fs::read_to_string(&manifest_path) {
        Ok(s) => s,
        Err(_) => {
            println!("[]");
            return;
        }
    };
    let items: Vec<DownloadItem> = serde_json::from_str(&raw).unwrap_or_default();
    if items.is_empty() {
        println!("[]");
        return;
    }
    let total = items.len();
    let items = Arc::new(items);
    let next_idx = Arc::new(AtomicUsize::new(0));
    let missing_indices = Arc::new(Mutex::new(Vec::<usize>::new()));
    let n_threads = workers.min(total);
    let mut handles = Vec::with_capacity(n_threads);
    for _ in 0..n_threads {
        let items = Arc::clone(&items);
        let next_idx = Arc::clone(&next_idx);
        let missing = Arc::clone(&missing_indices);
        handles.push(thread::spawn(move || loop {
            let idx = next_idx.fetch_add(1, Ordering::Relaxed);
            if idx >= items.len() {
                break;
            }
            let it = &items[idx];
            let p = Path::new(&it.dest);
            let mut ok = false;
            if p.is_file() {
                if let Some(expected) = it.sha1.as_ref().filter(|s| !s.is_empty()) {
                    if let Ok(actual) = sha1_hex(p) {
                        ok = actual.eq_ignore_ascii_case(expected);
                    }
                } else if let Some(sz) = it.size.filter(|&s| s > 0) {
                    if let Ok(md) = fs::metadata(p) {
                        ok = md.len() == sz;
                    }
                } else {
                    ok = true;
                }
            }
            if !ok {
                missing.lock().unwrap().push(idx);
            }
        }));
    }
    for h in handles {
        let _ = h.join();
    }
    let mut out = missing_indices.lock().unwrap().clone();
    out.sort_unstable();
    println!("{}", serde_json::to_string(&out).unwrap());
}

fn cmd_fetch_url(args: &[String]) {
    let mut url = String::new();
    let mut timeout_ms: u64 = 12000;
    let mut i = 0;
    while i < args.len() {
        match args[i].as_str() {
            "--timeout-ms" if i + 1 < args.len() => {
                timeout_ms = args[i + 1].parse::<u64>().unwrap_or(12000).clamp(1000, 60000);
                i += 2;
            }
            _ => {
                if url.is_empty() && !args[i].starts_with('-') {
                    url = args[i].clone();
                }
                i += 1;
            }
        }
    }
    if url.is_empty() {
        std::process::exit(2);
    }
    let agent = ureq::AgentBuilder::new()
        .timeout_connect(Duration::from_millis(6000.min(timeout_ms)))
        .timeout_read(Duration::from_millis(timeout_ms))
        .user_agent("ObsidianClient/2.1.0 (Rust-Core)")
        .build();
    match agent.get(&url).call() {
        Ok(resp) => {
            let mut body = String::new();
            if resp.into_reader().read_to_string(&mut body).is_ok() {
                print!("{}", body);
                return;
            }
            std::process::exit(1);
        }
        Err(e) => {
            eprintln!("{}", e);
            std::process::exit(1);
        }
    }
}


fn hash_file_both(path: &Path) -> io::Result<(String, String, u64)> {
    let mut file = File::open(path)?;
    let mut h1 = Sha1::new();
    let mut h2 = Sha256::new();
    let mut buf = [0u8; 131072];
    let mut total: u64 = 0;
    loop {
        let n = file.read(&mut buf)?;
        if n == 0 {
            break;
        }
        h1.update(&buf[..n]);
        h2.update(&buf[..n]);
        total += n as u64;
    }
    let sha1: String = h1.finalize().iter().map(|b| format!("{:02x}", b)).collect();
    let sha256: String = h2.finalize().iter().map(|b| format!("{:02x}", b)).collect();
    Ok((sha1, sha256, total))
}

fn cmd_hash_file(args: &[String]) {
    let path = match args.first() {
        Some(p) => PathBuf::from(p),
        None => std::process::exit(2),
    };
    match hash_file_both(&path) {
        Ok((sha1, sha256, total)) => {
            println!(r#"{{"sha1":"{}","sha256":"{}","size":{}}}"#, sha1, sha256, total);
        }
        Err(e) => {
            eprintln!("{}", e);
            std::process::exit(1);
        }
    }
}

#[derive(Serialize)]
struct PackEntry {
    name: String,
    filename: String,
    is_dir: bool,
    size_kb: f64,
    mtime: u64,
}

fn cmd_scan_packs(args: &[String]) {
    let dir = match args.first() {
        Some(d) => PathBuf::from(d),
        None => {
            println!("[]");
            return;
        }
    };
    let mut out: Vec<PackEntry> = Vec::new();
    if let Ok(rd) = fs::read_dir(&dir) {
        for ent in rd.flatten() {
            let p = ent.path();
            let fname = match p.file_name().and_then(|s| s.to_str()) {
                Some(s) => s.to_string(),
                None => continue,
            };
            if fname.starts_with('.') {
                continue;
            }
            let md = match ent.metadata() {
                Ok(m) => m,
                Err(_) => continue,
            };
            let is_dir = md.is_dir();
            let low = fname.to_lowercase();
            if !is_dir && !low.ends_with(".zip") {
                continue;
            }
            let size_kb = if is_dir { 0.0 } else { (md.len() as f64 / 1024.0 * 10.0).round() / 10.0 };
            let mtime = md
                .modified()
                .ok()
                .and_then(|t| t.duration_since(std::time::UNIX_EPOCH).ok())
                .map(|d| d.as_secs())
                .unwrap_or(0);
            let name = if low.ends_with(".zip") {
                fname[..fname.len() - 4].to_string()
            } else {
                fname.clone()
            };
            out.push(PackEntry {
                name,
                filename: fname,
                is_dir,
                size_kb,
                mtime,
            });
        }
    }
    out.sort_by(|a, b| a.name.to_lowercase().cmp(&b.name.to_lowercase()));
    println!("{}", serde_json::to_string(&out).unwrap());
}

fn add_dir_to_zip(
    zipw: &mut zip::ZipWriter<File>,
    base: &Path,
    cur: &Path,
    prefix: &str,
    count: &mut usize,
) -> io::Result<()> {
    let opts = zip::write::SimpleFileOptions::default().compression_method(zip::CompressionMethod::Deflated);
    for ent in fs::read_dir(cur)?.flatten() {
        let p = ent.path();
        let rel_raw = match p.strip_prefix(base) {
            Ok(r) => r.to_string_lossy().replace('\\', "/"),
            Err(_) => continue,
        };
        let rel = if prefix.is_empty() {
            rel_raw
        } else {
            format!("{}/{}", prefix.trim_end_matches('/'), rel_raw)
        };
        if p.is_dir() {
            add_dir_to_zip(zipw, base, &p, prefix, count)?;
        } else if p.is_file() {
            zipw.start_file(&rel, opts).map_err(|e| io::Error::new(io::ErrorKind::Other, e))?;
            let mut f = File::open(&p)?;
            io::copy(&mut f, zipw)?;
            *count += 1;
        }
    }
    Ok(())
}

fn cmd_archive_dir(args: &[String]) {
    let mut positional: Vec<String> = Vec::new();
    let mut prefix = String::new();
    let mut i = 0;
    while i < args.len() {
        if args[i] == "--prefix" && i + 1 < args.len() {
            prefix = args[i + 1].clone();
            i += 2;
        } else {
            positional.push(args[i].clone());
            i += 1;
        }
    }
    if positional.len() < 2 {
        std::process::exit(2);
    }
    let src = PathBuf::from(&positional[0]);
    let dst = PathBuf::from(&positional[1]);
    if let Some(parent) = dst.parent() {
        let _ = fs::create_dir_all(parent);
    }
    let tmp_dst = dst.with_extension("zip.part");
    let out_file = match File::create(&tmp_dst) {
        Ok(f) => f,
        Err(e) => {
            eprintln!("{}", e);
            std::process::exit(1);
        }
    };
    let mut zipw = zip::ZipWriter::new(out_file);
    let mut count: usize = 0;
    if let Err(e) = add_dir_to_zip(&mut zipw, &src, &src, &prefix, &mut count) {
        let _ = fs::remove_file(&tmp_dst);
        eprintln!("{}", e);
        std::process::exit(1);
    }
    if let Err(e) = zipw.finish() {
        let _ = fs::remove_file(&tmp_dst);
        eprintln!("{}", e);
        std::process::exit(1);
    }
    if let Err(e) = fs::rename(&tmp_dst, &dst) {
        let _ = fs::remove_file(&tmp_dst);
        eprintln!("{}", e);
        std::process::exit(1);
    }
    let sz = fs::metadata(&dst).map(|m| m.len()).unwrap_or(0);
    println!(r#"{{"files":{},"bytes":{}}}"#, count, sz);
}

#[derive(Serialize)]
struct HashBatchEntry {
    path: String,
    sha1: String,
    sha256: String,
    size: u64,
    ok: bool,
}

fn cmd_hash_batch(args: &[String]) {
    let mut workers: usize = 8;
    let mut manifest_path = String::new();
    let mut i = 0;
    while i < args.len() {
        match args[i].as_str() {
            "--workers" if i + 1 < args.len() => {
                workers = args[i + 1].parse().unwrap_or(8).clamp(1, 32);
                i += 2;
            }
            "--manifest" if i + 1 < args.len() => {
                manifest_path = args[i + 1].clone();
                i += 2;
            }
            _ => i += 1,
        }
    }
    let raw = match fs::read_to_string(&manifest_path) {
        Ok(s) => s,
        Err(e) => {
            eprintln!("{}", e);
            std::process::exit(1);
        }
    };
    let paths: Vec<String> = serde_json::from_str(&raw).unwrap_or_default();
    if paths.is_empty() {
        println!("[]");
        return;
    }
    let paths_arc = Arc::new(paths);
    let next_idx = Arc::new(AtomicUsize::new(0));
    let results: Arc<Mutex<Vec<(usize, HashBatchEntry)>>> = Arc::new(Mutex::new(Vec::new()));
    let n_workers = workers.min(paths_arc.len());
    let mut handles = Vec::new();
    for _ in 0..n_workers {
        let p_ref = Arc::clone(&paths_arc);
        let idx_ref = Arc::clone(&next_idx);
        let res_ref = Arc::clone(&results);
        handles.push(thread::spawn(move || loop {
            let idx = idx_ref.fetch_add(1, Ordering::Relaxed);
            if idx >= p_ref.len() {
                break;
            }
            let p_str = &p_ref[idx];
            let entry = match hash_file_both(Path::new(p_str)) {
                Ok((sha1, sha256, size)) => HashBatchEntry {
                    path: p_str.clone(),
                    sha1,
                    sha256,
                    size,
                    ok: true,
                },
                Err(_) => HashBatchEntry {
                    path: p_str.clone(),
                    sha1: String::new(),
                    sha256: String::new(),
                    size: 0,
                    ok: false,
                },
            };
            if let Ok(mut guard) = res_ref.lock() {
                guard.push((idx, entry));
            }
        }));
    }
    for h in handles {
        let _ = h.join();
    }
    let mut locked = results.lock().unwrap();
    locked.sort_by_key(|(idx, _)| *idx);
    let ordered: Vec<&HashBatchEntry> = locked.iter().map(|(_, e)| e).collect();
    println!("{}", serde_json::to_string(&ordered).unwrap());
}

fn is_zip_symlink(unix_mode: Option<u32>) -> bool {
    match unix_mode {
        Some(m) => (m & 0o170000) == 0o120000,
        None => false,
    }
}

fn validate_safe_rel_path(name: &str) -> Result<PathBuf, String> {
    let norm = name.replace('\\', "/");
    if norm.is_empty() || norm.starts_with('/') {
        return Err(format!("Unsafe archive entry path: {}", name));
    }
    let mut out = PathBuf::new();
    for (idx, part) in norm.split('/').enumerate() {
        if part.is_empty() || part == "." {
            continue;
        }
        if part == ".." || (idx == 0 && part.contains(':')) {
            return Err(format!("Unsafe archive entry path: {}", name));
        }
        out.push(part);
    }
    if out.as_os_str().is_empty() {
        return Err(format!("Empty archive entry path: {}", name));
    }
    Ok(out)
}

fn cmd_safe_extract_zip(args: &[String]) {
    if args.len() < 2 {
        std::process::exit(2);
    }
    let zip_path = PathBuf::from(&args[0]);
    let dest_dir = PathBuf::from(&args[1]);
    if let Err(e) = fs::create_dir_all(&dest_dir) {
        eprintln!("{}", e);
        std::process::exit(1);
    }
    let root = match dest_dir.canonicalize() {
        Ok(r) => r,
        Err(e) => {
            eprintln!("{}", e);
            std::process::exit(1);
        }
    };
    let file = match File::open(&zip_path) {
        Ok(f) => f,
        Err(e) => {
            eprintln!("{}", e);
            std::process::exit(1);
        }
    };
    let mut archive = match zip::ZipArchive::new(file) {
        Ok(a) => a,
        Err(e) => {
            eprintln!("{}", e);
            std::process::exit(1);
        }
    };

    // Pass 1: validate every entry before extracting anything
    for i in 0..archive.len() {
        let entry = match archive.by_index(i) {
            Ok(e) => e,
            Err(e) => {
                eprintln!("{}", e);
                std::process::exit(1);
            }
        };
        if is_zip_symlink(entry.unix_mode()) {
            eprintln!("Archive contains unsupported symbolic link: {}", entry.name());
            std::process::exit(1);
        }
        if entry.is_dir() && entry.name().trim_matches('/').is_empty() {
            continue;
        }
        if let Err(msg) = validate_safe_rel_path(entry.name()) {
            eprintln!("{}", msg);
            std::process::exit(1);
        }
    }

    // Pass 2: extract validated entries
    let mut extracted: usize = 0;
    for i in 0..archive.len() {
        let mut entry = match archive.by_index(i) {
            Ok(e) => e,
            Err(e) => {
                eprintln!("{}", e);
                std::process::exit(1);
            }
        };
        let norm = entry.name().replace('\\', "/");
        if entry.is_dir() || norm.ends_with('/') {
            if let Ok(rel) = validate_safe_rel_path(&norm) {
                let _ = fs::create_dir_all(root.join(rel));
            }
            continue;
        }
        let rel = match validate_safe_rel_path(&norm) {
            Ok(r) => r,
            Err(e) => {
                eprintln!("{}", e);
                std::process::exit(1);
            }
        };
        let target = root.join(rel);
        if let Some(parent) = target.parent() {
            if let Err(e) = fs::create_dir_all(parent) {
                eprintln!("{}", e);
                std::process::exit(1);
            }
        }
        let mut out_f = match File::create(&target) {
            Ok(f) => f,
            Err(e) => {
                eprintln!("{}", e);
                std::process::exit(1);
            }
        };
        if let Err(e) = io::copy(&mut entry, &mut out_f) {
            eprintln!("{}", e);
            std::process::exit(1);
        }
        extracted += 1;
    }
    println!(r#"{{"extracted":{}}}"#, extracted);
}

#[derive(Deserialize)]
struct NativeJarSpec {
    jar: String,
    #[serde(default)]
    excludes: Vec<String>,
}

fn cmd_extract_natives(args: &[String]) {
    let mut manifest_path = String::new();
    let mut dest_dir = String::new();
    let mut i = 0;
    while i < args.len() {
        match args[i].as_str() {
            "--manifest" if i + 1 < args.len() => {
                manifest_path = args[i + 1].clone();
                i += 2;
            }
            "--dest" if i + 1 < args.len() => {
                dest_dir = args[i + 1].clone();
                i += 2;
            }
            _ => i += 1,
        }
    }
    if manifest_path.is_empty() || dest_dir.is_empty() {
        std::process::exit(2);
    }
    let raw = match fs::read_to_string(&manifest_path) {
        Ok(s) => s,
        Err(e) => {
            eprintln!("{}", e);
            std::process::exit(1);
        }
    };
    let specs: Vec<NativeJarSpec> = serde_json::from_str(&raw).unwrap_or_default();
    let dest = PathBuf::from(&dest_dir);
    let _ = fs::create_dir_all(&dest);
    let root = match dest.canonicalize() {
        Ok(r) => r,
        Err(e) => {
            eprintln!("{}", e);
            std::process::exit(1);
        }
    };
    let mut extracted: usize = 0;
    let mut skipped: usize = 0;

    for spec in specs {
        let jar_path = PathBuf::from(&spec.jar);
        let file = match File::open(&jar_path) {
            Ok(f) => f,
            Err(_) => continue,
        };
        let mut archive = match zip::ZipArchive::new(file) {
            Ok(a) => a,
            Err(_) => continue,
        };
        for idx in 0..archive.len() {
            let mut entry = match archive.by_index(idx) {
                Ok(e) => e,
                Err(_) => continue,
            };
            let member = entry.name().replace('\\', "/");
            if entry.is_dir() || member.ends_with('/') || member.starts_with("META-INF/") {
                continue;
            }
            if is_zip_symlink(entry.unix_mode()) {
                continue;
            }
            if spec.excludes.iter().any(|ex| member.starts_with(ex)) {
                continue;
            }
            let rel = match validate_safe_rel_path(&member) {
                Ok(r) => r,
                Err(_) => continue,
            };
            let target = root.join(rel);
            if let Ok(md) = fs::metadata(&target) {
                if md.is_file() && md.len() > 0 {
                    skipped += 1;
                    continue;
                }
            }
            if let Some(parent) = target.parent() {
                let _ = fs::create_dir_all(parent);
            }
            let tmp_target = target.with_extension("nat.part");
            if let Ok(mut out_f) = File::create(&tmp_target) {
                if io::copy(&mut entry, &mut out_f).is_ok() {
                    if fs::rename(&tmp_target, &target).is_ok() {
                        extracted += 1;
                        continue;
                    }
                }
                let _ = fs::remove_file(&tmp_target);
            }
        }
    }
    println!(r#"{{"extracted":{},"skipped":{}}}"#, extracted, skipped);
}

fn dir_size_and_files(path: &Path) -> (u64, u64) {
    let mut bytes: u64 = 0;
    let mut files: u64 = 0;
    let mut stack: Vec<PathBuf> = vec![path.to_path_buf()];
    while let Some(cur) = stack.pop() {
        if let Ok(rd) = fs::read_dir(&cur) {
            for ent in rd.flatten() {
                if let Ok(ft) = ent.file_type() {
                    if ft.is_symlink() {
                        continue;
                    }
                    if ft.is_dir() {
                        stack.push(ent.path());
                    } else if ft.is_file() {
                        files += 1;
                        if let Ok(md) = ent.metadata() {
                            bytes += md.len();
                        }
                    }
                }
            }
        }
    }
    (bytes, files)
}

#[derive(Serialize)]
struct WorldEntry {
    name: String,
    size_mb: f64,
    size_bytes: u64,
    mtime: u64,
    has_level_dat: bool,
    icon_uri: String,
}

fn cmd_scan_worlds(args: &[String]) {
    let dir = match args.first() {
        Some(d) => PathBuf::from(d),
        None => {
            println!("[]");
            return;
        }
    };
    let mut subdirs: Vec<PathBuf> = Vec::new();
    if let Ok(rd) = fs::read_dir(&dir) {
        for ent in rd.flatten() {
            if let Ok(ft) = ent.file_type() {
                if ft.is_dir() {
                    subdirs.push(ent.path());
                }
            }
        }
    }
    if subdirs.is_empty() {
        println!("[]");
        return;
    }
    let dirs_arc = Arc::new(subdirs);
    let next_idx = Arc::new(AtomicUsize::new(0));
    let out_arc: Arc<Mutex<Vec<WorldEntry>>> = Arc::new(Mutex::new(Vec::new()));
    let n_workers = 8.min(dirs_arc.len());
    let mut handles = Vec::new();
    for _ in 0..n_workers {
        let d_ref = Arc::clone(&dirs_arc);
        let idx_ref = Arc::clone(&next_idx);
        let o_ref = Arc::clone(&out_arc);
        handles.push(thread::spawn(move || loop {
            let idx = idx_ref.fetch_add(1, Ordering::Relaxed);
            if idx >= d_ref.len() {
                break;
            }
            let entry = &d_ref[idx];
            let name = match entry.file_name().and_then(|s| s.to_str()) {
                Some(s) => s.to_string(),
                None => continue,
            };
            let (total_bytes, _) = dir_size_and_files(entry);
            let mtime = fs::metadata(entry)
                .ok()
                .and_then(|m| m.modified().ok())
                .and_then(|t| t.duration_since(std::time::UNIX_EPOCH).ok())
                .map(|d| d.as_secs())
                .unwrap_or(0);
            let has_level_dat = entry.join("level.dat").is_file();
            let icon_path = entry.join("icon.png");
            let icon_uri = if icon_path.is_file() {
                fs::read(&icon_path)
                    .ok()
                    .filter(|b| b.len() <= 262144)
                    .map(|b| format!("data:image/png;base64,{}", base64::engine::general_purpose::STANDARD.encode(b)))
                    .unwrap_or_default()
            } else {
                String::new()
            };
            let size_mb = (total_bytes as f64 / (1024.0 * 1024.0) * 100.0).round() / 100.0;
            if let Ok(mut guard) = o_ref.lock() {
                guard.push(WorldEntry {
                    name,
                    size_mb,
                    size_bytes: total_bytes,
                    mtime,
                    has_level_dat,
                    icon_uri,
                });
            }
        }));
    }
    for h in handles {
        let _ = h.join();
    }
    let mut worlds = out_arc.lock().unwrap();
    worlds.sort_by(|a, b| b.mtime.cmp(&a.mtime));
    println!("{}", serde_json::to_string(&*worlds).unwrap());
}

fn cmd_dir_stats(args: &[String]) {
    let dir = match args.first() {
        Some(d) => PathBuf::from(d),
        None => std::process::exit(2),
    };
    let (bytes, files) = dir_size_and_files(&dir);
    let mods_count = fs::read_dir(dir.join("mods"))
        .map(|rd| {
            rd.flatten()
                .filter(|e| {
                    e.file_name()
                        .to_str()
                        .map(|n| n.ends_with(".jar") || n.ends_with(".jar.disabled"))
                        .unwrap_or(false)
                })
                .count()
        })
        .unwrap_or(0);
    let worlds_count = fs::read_dir(dir.join("saves"))
        .map(|rd| rd.flatten().filter(|e| e.file_type().map(|t| t.is_dir()).unwrap_or(false)).count())
        .unwrap_or(0);
    println!(
        r#"{{"bytes":{},"files":{},"mods_count":{},"worlds_count":{}}}"#,
        bytes, files, mods_count, worlds_count
    );
}

#[derive(Serialize)]
struct CrashDiagnosis {
    exit_code: i32,
    title: &'static str,
    advice: &'static str,
    action_id: &'static str,
    action_label: &'static str,
}

fn cmd_analyze_crash(args: &[String]) {
    let mut exit_code: i32 = 1;
    let mut log_path: Option<PathBuf> = None;
    let mut use_stdin = false;
    let mut i = 0;
    while i < args.len() {
        match args[i].as_str() {
            "--exit-code" if i + 1 < args.len() => {
                exit_code = args[i + 1].parse().unwrap_or(1);
                i += 2;
            }
            "--stdin" => {
                use_stdin = true;
                i += 1;
            }
            other => {
                log_path = Some(PathBuf::from(other));
                i += 1;
            }
        }
    }
    if exit_code == 0 {
        println!("null");
        return;
    }
    let text = if use_stdin {
        let mut s = String::new();
        let _ = io::stdin().read_to_string(&mut s);
        s
    } else if let Some(p) = log_path {
        let mut f = match File::open(&p) {
            Ok(f) => f,
            Err(_) => {
                println!("null");
                return;
            }
        };
        let len = f.metadata().map(|m| m.len()).unwrap_or(0);
        if len > 262144 {
            let _ = f.seek(SeekFrom::Start(len - 262144));
        }
        let mut buf = Vec::new();
        let _ = f.read_to_end(&mut buf);
        String::from_utf8_lossy(&buf).into_owned()
    } else {
        String::new()
    };
    let low = text.to_lowercase();
    let rules: &[(&[&str], &str, &str, &str, &str)] = &[
        (
            &["vk_error_initialization_failed", "failed to enumerate surface present modes", "vulkangpusurface", "vk_khr_wayland_surface"],
            "Vulkan Wayland Surface Error (NVIDIA Legacy Driver)",
            "NVIDIA 470.xx / legacy drivers fail to enumerate Vulkan present modes under Wayland. Switch Linux Display Backend to X11 (XWayland) to fix immediately.",
            "fix_vulkan_x11",
            "Apply X11 / XWayland Fix Now",
        ),
        (
            &["outofmemoryerror", "java heap space", "gc overhead limit exceeded"],
            "Out of Memory (RAM Exhausted)",
            "Minecraft ran out of allocated heap memory. Increase RAM in Java Engine or click Auto-Tune Optimal RAM.",
            "auto_ram",
            "Auto-Tune Optimal RAM",
        ),
        (
            &["unsupportedclassversionerror", "class file version "],
            "Java Version Mismatch",
            "This Minecraft version or mod requires a newer Java runtime (usually Java 21 for MC 1.20.5+ or Java 17 for MC 1.18–1.20.4). Switch Java Mode to Auto.",
            "java_auto",
            "Switch Java to Auto",
        ),
        (
            &["glfw error", "opengl", "pixel format not accelerated", "glxbadfbconfig", "failed to create window"],
            "Graphics / OpenGL Driver Error",
            "GPU driver or OpenGL context failed. On Linux, try toggling Discrete GPU Offload in Boost & Mods or updating Mesa/NVIDIA drivers.",
            "open_boost",
            "Open Boost & GPU Settings",
        ),
        (
            &["incompatible mods found", "modresolutionexception", "missing or unsupported mandatory dependencies"],
            "Mod Dependency / Version Conflict",
            "One or more .jar mods in this profile are incompatible with your Minecraft version or missing a library mod. Toggle suspect mods off in Boost & Mods.",
            "open_boost",
            "Open Installed Mods Manager",
        ),
        (
            &["mixinapplyerror", "mixintransformererror"],
            "Mod Mixin Conflict",
            "Two mods tried to patch the same Minecraft class. Disable the conflicting mod in Installed Mods Manager.",
            "open_boost",
            "Open Installed Mods Manager",
        ),
        (
            &["unrecognized vm option", "could not create the java virtual machine"],
            "Invalid JVM Argument",
            "A custom JVM flag is unsupported by the selected Java version. Switch JVM Preset to 'Obsidian Ultra FPS'.",
            "reset_jvm",
            "Reset JVM to Obsidian Ultra",
        ),
        (
            &["invalid session", "session id is invalid", "failed to verify username", "authentication servers are down"],
            "Expired or Invalid Minecraft Session",
            "Your Microsoft authentication token expired or was rejected by the server. Open Accounts and refresh your Microsoft session (or switch to an offline account for cracked servers).",
            "open_accounts",
            "Open Accounts & Refresh",
        ),
        (
            &["noclassdeffounderror", "classnotfoundexception", "could not find required mod"],
            "Missing Required Library Mod",
            "A mod is missing a required dependency (such as Fabric API, Cloth Config, or Architectury). Check your installed mods in Boost & Mods.",
            "open_boost",
            "Open Installed Mods Manager",
        ),
        (
            &["unsatisfiedlinkerror", "failed to locate library"],
            "Corrupted or Missing Native Library (LWJGL)",
            "A required native graphics or audio library failed to load. Re-launch or repair the version from the Versions tab to re-extract natives cleanly.",
            "open_console",
            "Inspect Live Console",
        ),
        (
            &["exception_access_violation", "sigsegv", "a fatal error has been detected by the java runtime environment"],
            "Native JVM / GPU Driver Crash",
            "Minecraft crashed inside native GPU driver or shader code. Update graphics drivers, test without shaders, or toggle Discrete GPU / X11 backend in Boost & Mods.",
            "open_boost",
            "Open Boost & GPU Settings",
        ),
    ];

    for (patterns, title, advice, action_id, action_label) in rules {
        if patterns.iter().any(|pat| low.contains(pat)) {
            let diag = CrashDiagnosis {
                exit_code,
                title,
                advice,
                action_id,
                action_label,
            };
            println!("{}", serde_json::to_string(&diag).unwrap());
            return;
        }
    }
    let fallback = serde_json::json!({
        "exit_code": exit_code,
        "title": format!("Minecraft Exited Unexpectedly (Code {})", exit_code),
        "advice": "Check the Live Console tab for the full stack trace, or try running Auto-Detect Best Performance in Boost & Mods.",
        "action_id": "open_console",
        "action_label": "Inspect Live Console"
    });
    println!("{}", fallback);
}


fn dir_size_recursive(path: &Path) -> u64 {
    let mut total: u64 = 0;
    if let Ok(entries) = fs::read_dir(path) {
        for entry in entries.flatten() {
            let p = entry.path();
            if p.is_dir() {
                total = total.saturating_add(dir_size_recursive(&p));
            } else if let Ok(m) = entry.metadata() {
                total = total.saturating_add(m.len());
            }
        }
    }
    total
}

fn cmd_clean_cache(args: &[String]) {
    let cache_dir = match args.first() {
        Some(p) => PathBuf::from(p),
        None => {
            eprintln!("clean-cache requires <cache_dir>");
            std::process::exit(1);
        }
    };
    let mut keep: Vec<String> = Vec::new();
    let mut i = 1;
    while i < args.len() {
        if args[i] == "--keep" && i + 1 < args.len() {
            keep.extend(args[i + 1].split(',').map(|s| s.trim().to_string()).filter(|s| !s.is_empty()));
            i += 2;
        } else {
            i += 1;
        }
    }
    let mut removed: usize = 0;
    let mut freed_bytes: u64 = 0;
    if cache_dir.is_dir() {
        if let Ok(entries) = fs::read_dir(&cache_dir) {
            for entry in entries.flatten() {
                let p = entry.path();
                let name = entry.file_name().to_string_lossy().to_string();
                if keep.iter().any(|k| k == &name) {
                    continue;
                }
                if p.is_dir() {
                    let sz = dir_size_recursive(&p);
                    if fs::remove_dir_all(&p).is_ok() {
                        freed_bytes = freed_bytes.saturating_add(sz);
                        removed += 1;
                    }
                } else if p.is_file() {
                    let sz = entry.metadata().map(|m| m.len()).unwrap_or(0);
                    if fs::remove_file(&p).is_ok() {
                        freed_bytes = freed_bytes.saturating_add(sz);
                        removed += 1;
                    }
                }
            }
        }
    }
    let freed_mb = ((freed_bytes as f64) / (1024.0 * 1024.0) * 100.0).round() / 100.0;
    let out = serde_json::json!({
        "removed": removed,
        "removed_files": removed,
        "freed_bytes": freed_bytes,
        "freed_mb": freed_mb
    });
    println!("{}", out);
}

fn read_png_dimensions(path: &Path) -> (u32, u32) {
    let mut f = match File::open(path) {
        Ok(f) => f,
        Err(_) => return (0, 0),
    };
    let mut hdr = [0u8; 24];
    if f.read_exact(&mut hdr).is_err() {
        return (0, 0);
    }
    if &hdr[0..8] == b"\x89PNG\r\n\x1a\n" && &hdr[12..16] == b"IHDR" {
        let w = u32::from_be_bytes([hdr[16], hdr[17], hdr[18], hdr[19]]);
        let h = u32::from_be_bytes([hdr[20], hdr[21], hdr[22], hdr[23]]);
        return (w, h);
    }
    (0, 0)
}

#[derive(Serialize)]
struct ScreenshotInfo {
    filename: String,
    size_bytes: u64,
    size_kb: f64,
    mtime: u64,
    width: u32,
    height: u32,
}

fn cmd_scan_screenshots(args: &[String]) {
    let shots_dir = match args.first() {
        Some(p) => PathBuf::from(p),
        None => {
            eprintln!("scan-screenshots requires <screenshots_dir>");
            std::process::exit(1);
        }
    };
    let limit: usize = args.get(1).and_then(|s| s.parse().ok()).unwrap_or(24).max(1);
    let mut items: Vec<ScreenshotInfo> = Vec::new();
    if shots_dir.is_dir() {
        if let Ok(entries) = fs::read_dir(&shots_dir) {
            for entry in entries.flatten() {
                let p = entry.path();
                if !p.is_file() {
                    continue;
                }
                let ext = p.extension().and_then(|e| e.to_str()).unwrap_or("").to_ascii_lowercase();
                if ext != "png" && ext != "jpg" && ext != "jpeg" {
                    continue;
                }
                let meta = match entry.metadata() {
                    Ok(m) => m,
                    Err(_) => continue,
                };
                let size_bytes = meta.len();
                if size_bytes > 4 * 1024 * 1024 {
                    continue;
                }
                let mtime = meta
                    .modified()
                    .ok()
                    .and_then(|t| t.duration_since(std::time::UNIX_EPOCH).ok())
                    .map(|d| d.as_secs())
                    .unwrap_or(0);
                let (w, h) = if ext == "png" { read_png_dimensions(&p) } else { (0, 0) };
                let size_kb = ((size_bytes as f64 / 1024.0) * 10.0).round() / 10.0;
                items.push(ScreenshotInfo {
                    filename: entry.file_name().to_string_lossy().to_string(),
                    size_bytes,
                    size_kb: if size_kb < 1.0 { 1.0 } else { size_kb },
                    mtime,
                    width: w,
                    height: h,
                });
            }
        }
    }
    items.sort_by(|a, b| b.mtime.cmp(&a.mtime));
    items.truncate(limit);
    println!("{}", serde_json::to_string(&items).unwrap_or_else(|_| "[]".to_string()));
}

fn cmd_tune_options(args: &[String]) {
    if args.len() < 2 {
        eprintln!("tune-options requires <options_path> <kv_json>");
        std::process::exit(1);
    }
    let options_path = PathBuf::from(&args[0]);
    let kv: HashMap<String, String> = match serde_json::from_str(&args[1]) {
        Ok(m) => m,
        Err(e) => {
            eprintln!("Invalid kv_json: {}", e);
            std::process::exit(1);
        }
    };
    if let Some(parent) = options_path.parent() {
        let _ = fs::create_dir_all(parent);
    }
    if !options_path.exists() {
        let mut keys: Vec<&String> = kv.keys().collect();
        keys.sort();
        let content = keys.iter().map(|k| format!("{}:{}", k, kv[*k])).collect::<Vec<_>>().join("\n") + "\n";
        let _ = fs::write(&options_path, content.as_bytes());
        let out = serde_json::json!({
            "updated": true,
            "created": true,
            "keys": kv.len(),
            "path": options_path.to_string_lossy()
        });
        println!("{}", out);
        return;
    }

    let orig_bak = options_path.with_file_name("options.txt.orig.bak");
    let latest_bak = options_path.with_file_name("options.txt.bak");
    if !orig_bak.exists() {
        let _ = fs::copy(&options_path, &orig_bak);
    }
    let _ = fs::copy(&options_path, &latest_bak);

    let raw = fs::read_to_string(&options_path).unwrap_or_default();
    let mut seen = std::collections::HashSet::new();
    let mut out_lines: Vec<String> = Vec::new();
    let mut changed = false;

    for line in raw.lines() {
        if let Some((k, v)) = line.split_once(':') {
            if let Some(new_val) = kv.get(k) {
                seen.insert(k.to_string());
                if v.trim() != new_val {
                    out_lines.push(format!("{}:{}", k, new_val));
                    changed = true;
                } else {
                    out_lines.push(line.to_string());
                }
                continue;
            }
        }
        out_lines.push(line.to_string());
    }
    let mut missing: Vec<&String> = kv.keys().filter(|k| !seen.contains(*k)).collect();
    missing.sort();
    for k in missing {
        out_lines.push(format!("{}:{}", k, kv[k]));
        changed = true;
    }

    if changed {
        let tmp_path = options_path.with_file_name(".tmp-options.txt");
        let body = out_lines.join("\n") + "\n";
        if fs::write(&tmp_path, body.as_bytes()).is_ok() {
            let _ = fs::rename(&tmp_path, &options_path);
        }
    }

    let out = serde_json::json!({
        "updated": changed,
        "created": false,
        "keys": kv.len(),
        "path": options_path.to_string_lossy()
    });
    println!("{}", out);
}


fn cmd_system_info(_args: &[String]) {
    let os = env::consts::OS;
    let arch = env::consts::ARCH;
    let cpu_cores = thread::available_parallelism().map(|n| n.get()).unwrap_or(4);
    let mut total_ram_mb: u64 = 0;
    #[cfg(target_os = "linux")]
    {
        if let Ok(meminfo) = fs::read_to_string("/proc/meminfo") {
            for line in meminfo.lines() {
                if let Some(rest) = line.strip_prefix("MemTotal:") {
                    if let Some(kb_str) = rest.split_whitespace().next() {
                        if let Ok(kb) = kb_str.parse::<u64>() {
                            total_ram_mb = kb / 1024;
                        }
                    }
                    break;
                }
            }
        }
    }
    let out = serde_json::json!({
        "os": os,
        "arch": arch,
        "cpu_cores": cpu_cores,
        "total_ram_mb": total_ram_mb
    });
    println!("{}", out);
}

fn cmd_check_java_installs(args: &[String]) {
    let mut found: Vec<serde_json::Value> = Vec::new();
    for dir_str in args {
        let root = Path::new(dir_str);
        if !root.is_dir() {
            continue;
        }
        if let Ok(entries) = fs::read_dir(root) {
            for entry in entries.flatten() {
                let p = entry.path();
                if !p.is_dir() {
                    continue;
                }
                let rel = p.join("release");
                let java_bin = if cfg!(windows) {
                    p.join("bin").join("java.exe")
                } else {
                    p.join("bin").join("java")
                };
                if !java_bin.is_file() {
                    continue;
                }
                let mut ver = String::new();
                if let Ok(txt) = fs::read_to_string(&rel) {
                    for line in txt.lines() {
                        if let Some(v) = line.strip_prefix("JAVA_VERSION=") {
                            ver = v.trim().trim_matches('"').to_string();
                            break;
                        }
                    }
                }
                found.push(serde_json::json!({
                    "home": p.to_string_lossy(),
                    "java_bin": java_bin.to_string_lossy(),
                    "version": ver
                }));
            }
        }
    }
    println!("{}", serde_json::json!({ "installs": found }));
}

fn cmd_prune_backups(args: &[String]) {
    let dir = args.first().map(PathBuf::from).unwrap_or_else(|| PathBuf::from("."));
    let keep: usize = args.get(1).and_then(|s| s.parse().ok()).unwrap_or(5);
    if !dir.is_dir() {
        println!("{}", serde_json::json!({ "removed": 0, "kept": 0 }));
        return;
    }
    let mut items: Vec<(std::time::SystemTime, PathBuf)> = Vec::new();
    if let Ok(entries) = fs::read_dir(&dir) {
        for e in entries.flatten() {
            let p = e.path();
            if p.is_file() {
                let mtime = e.metadata().and_then(|m| m.modified()).unwrap_or(std::time::UNIX_EPOCH);
                items.push((mtime, p));
            }
        }
    }
    items.sort_by(|a, b| b.0.cmp(&a.0));
    let mut removed = 0usize;
    for (_, p) in items.iter().skip(keep) {
        if fs::remove_file(p).is_ok() {
            removed += 1;
        }
    }
    let kept = items.len().saturating_sub(removed);
    println!("{}", serde_json::json!({ "removed": removed, "kept": kept }));
}

fn main() {
    let args: Vec<String> = env::args().skip(1).collect();
    match args.first().map(|s| s.as_str()) {
        Some("version") => {
            println!(r#"{{"name":"obsidian-core","version":"2.1.0","engine":"rust","capabilities":["download-batch","ping-servers","scan-mods","verify-files","fetch-url","hash-file","hash-batch","scan-packs","scan-worlds","archive-dir","safe-extract-zip","extract-natives","dir-stats","analyze-crash","clean-cache","scan-screenshots","tune-options","system-info","check-java-installs","prune-backups"]}}"#);
        }
        Some("download-batch") => cmd_download_batch(&args[1..]),
        Some("ping-servers") => cmd_ping_servers(&args[1..]),
        Some("scan-mods") => cmd_scan_mods(&args[1..]),
        Some("verify-files") => cmd_verify_files(&args[1..]),
        Some("fetch-url") => cmd_fetch_url(&args[1..]),
        Some("hash-file") => cmd_hash_file(&args[1..]),
        Some("hash-batch") => cmd_hash_batch(&args[1..]),
        Some("scan-packs") => cmd_scan_packs(&args[1..]),
        Some("scan-worlds") => cmd_scan_worlds(&args[1..]),
        Some("archive-dir") => cmd_archive_dir(&args[1..]),
        Some("safe-extract-zip") => cmd_safe_extract_zip(&args[1..]),
        Some("extract-natives") => cmd_extract_natives(&args[1..]),
        Some("dir-stats") => cmd_dir_stats(&args[1..]),
        Some("analyze-crash") => cmd_analyze_crash(&args[1..]),
        Some("clean-cache") => cmd_clean_cache(&args[1..]),
        Some("scan-screenshots") => cmd_scan_screenshots(&args[1..]),
        Some("tune-options") => cmd_tune_options(&args[1..]),
        Some("system-info") => cmd_system_info(&args[1..]),
        Some("check-java-installs") => cmd_check_java_installs(&args[1..]),
        Some("prune-backups") => cmd_prune_backups(&args[1..]),
        _ => {
            eprintln!("Usage: obsidian-core <version|download-batch|ping-servers|scan-mods|verify-files|fetch-url|hash-file|hash-batch|scan-packs|scan-worlds|archive-dir|safe-extract-zip|extract-natives|dir-stats|analyze-crash|clean-cache|scan-screenshots|tune-options>");
            std::process::exit(1);
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_validate_safe_rel_path_blocks_traversal() {
        assert!(validate_safe_rel_path("../../etc/passwd").is_err());
        assert!(validate_safe_rel_path("/abs/path.txt").is_err());
        assert!(validate_safe_rel_path("mods\\..\\evil.jar").is_err());
        assert!(validate_safe_rel_path("").is_err());
        assert!(validate_safe_rel_path("mods/sodium-fabric.jar").is_ok());
    }

    #[test]
    fn test_parse_server_host_port_cases() {
        assert_eq!(
            parse_server_host_port("mc.hypixel.net"),
            Some(("mc.hypixel.net".to_string(), 25565))
        );
        assert_eq!(
            parse_server_host_port("play.example.com:25577"),
            Some(("play.example.com".to_string(), 25577))
        );
        assert_eq!(parse_server_host_port(""), None);
    }

    #[test]
    fn test_is_safe_png_favicon_validation() {
        assert!(is_safe_png_favicon("data:image/png;base64,iVBORw0KGgo="));
        assert!(!is_safe_png_favicon("data:image/svg+xml,<svg></svg>"));
        assert!(!is_safe_png_favicon("http://evil.example/icon.png"));
    }

    #[test]
    fn test_pack_varint_encoding() {
        assert_eq!(pack_varint(0), vec![0x00]);
        assert_eq!(pack_varint(127), vec![0x7f]);
        assert_eq!(pack_varint(128), vec![0x80, 0x01]);
        assert_eq!(pack_varint(25565), vec![0xdd, 0xc7, 0x01]);
    }

    #[test]
    fn test_is_zip_symlink_detection() {
        assert!(is_zip_symlink(Some(0o120777)));
        assert!(!is_zip_symlink(Some(0o100644)));
        assert!(!is_zip_symlink(None));
    }

    #[test]
    fn test_extract_toml_field() {
        let toml = "modId=\"sodium\"\nversion=\"0.6.0\"\n";
        assert_eq!(extract_toml_field(toml, "modId"), Some("sodium".to_string()));
        assert_eq!(extract_toml_field(toml, "version"), Some("0.6.0".to_string()));
        assert_eq!(extract_toml_field(toml, "missing"), None);
    }
}
