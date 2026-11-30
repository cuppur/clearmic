use serde::Deserialize;
use serde_json::{json, Value};
use std::{
    io::{BufRead, BufReader, Write},
    os::windows::process::CommandExt,
    path::PathBuf,
    process::{Child, ChildStdin, Command, Stdio},
    sync::mpsc::{self, Receiver},
    thread,
    time::{Duration, Instant},
};

#[derive(Deserialize)]
#[serde(tag = "name", rename_all = "snake_case")]
pub enum EngineCommand {
    Status,
    Refresh,
    StartupGet,
    StartupSave {
        enabled: bool,
        automatic: bool,
    },
    StartMonitor {
        #[serde(rename = "inputId")]
        input_id: u32,
        mode: String,
        buffer: u16,
    },
    StartConference {
        #[serde(rename = "inputId")]
        input_id: u32,
        mode: String,
        buffer: u16,
    },
    StopMonitor,
    MonitorSource {
        original: bool,
    },
    ConferenceSource {
        original: bool,
    },
    ConferencePause {
        paused: bool,
    },
    JobCancel,
    VoiceEnroll {
        #[serde(rename = "inputId")]
        input_id: u32,
    },
    VoiceImport {
        #[serde(skip)]
        path: String,
    },
    VoiceReport,
    VoiceRemove,
    ComparisonRecord {
        #[serde(rename = "inputId")]
        input_id: u32,
        mode: String,
    },
    ComparisonImport {
        #[serde(skip)]
        path: String,
        mode: String,
    },
    ComparisonRepeat {
        mode: String,
    },
    ComparisonRaw,
    ComparisonProcessed,
    ComparisonFolder,
    DiagnosticsExport,
}

impl EngineCommand {
    fn request(&self, id: u64) -> Result<Value, String> {
        let launcher =
            || std::env::current_exe().map_err(|_| "无法确定 ClearMic 的程序路径。".to_string());
        let (command, args) = match self {
            Self::Status => ("status", json!({})),
            Self::Refresh => ("refresh", json!({})),
            Self::StartupGet => ("startup_get", json!({ "launcher": launcher()? })),
            Self::StartupSave { enabled, automatic } => (
                "startup_save",
                json!({ "launcher": launcher()?, "enabled": enabled, "automatic": automatic }),
            ),
            Self::StartMonitor {
                input_id,
                mode,
                buffer,
            } => (
                "start_monitor",
                json!({ "inputId": input_id, "mode": mode, "buffer": buffer }),
            ),
            Self::StartConference {
                input_id,
                mode,
                buffer,
            } => (
                "start_conference",
                json!({ "inputId": input_id, "mode": mode, "buffer": buffer }),
            ),
            Self::StopMonitor => ("stop_monitor", json!({})),
            Self::MonitorSource { original } => ("monitor_source", json!({ "original": original })),
            Self::ConferenceSource { original } => {
                ("conference_source", json!({ "original": original }))
            }
            Self::ConferencePause { paused } => ("conference_pause", json!({ "paused": paused })),
            Self::JobCancel => ("job_cancel", json!({})),
            Self::VoiceEnroll { input_id } => ("voice_enroll", json!({ "inputId": input_id })),
            Self::VoiceImport { path } => ("voice_import", json!({ "path": path })),
            Self::VoiceReport => ("voice_report", json!({})),
            Self::VoiceRemove => ("voice_remove", json!({})),
            Self::ComparisonRecord { input_id, mode } => (
                "comparison_record",
                json!({ "inputId": input_id, "mode": mode }),
            ),
            Self::ComparisonImport { path, mode } => {
                ("comparison_import", json!({ "path": path, "mode": mode }))
            }
            Self::ComparisonRepeat { mode } => ("comparison_repeat", json!({ "mode": mode })),
            Self::ComparisonRaw => ("comparison_raw", json!({})),
            Self::ComparisonProcessed => ("comparison_processed", json!({})),
            Self::ComparisonFolder => ("comparison_folder", json!({})),
            Self::DiagnosticsExport => ("diagnostics_export", json!({})),
        };
        Ok(json!({ "version": 1, "id": id, "command": command, "args": args }))
    }
}

struct Process {
    child: Child,
    input: Option<ChildStdin>,
    replies: Receiver<Result<Value, String>>,
}

impl Process {
    fn start() -> Result<Self, String> {
        let mut child = engine_command()?
            .env("PYTHONUTF8", "1")
            .creation_flags(0x08000000) // CREATE_NO_WINDOW
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::null())
            .spawn()
            .map_err(|err| format!("无法启动本地音频引擎。请检查项目的 Python 环境（{err}）。"))?;
        let input = child.stdin.take();
        let output = child.stdout.take().expect("configured piped stdout");
        let (sender, replies) = mpsc::sync_channel(1);
        thread::spawn(move || {
            for line in BufReader::new(output).lines() {
                let result = line
                    .map_err(|err| err.to_string())
                    .and_then(|line| serde_json::from_str(&line).map_err(|err| err.to_string()));
                let failed = result.is_err();
                if sender.send(result).is_err() || failed {
                    break;
                }
            }
        });
        Ok(Self {
            child,
            input,
            replies,
        })
    }

    fn roundtrip(&mut self, message: Value, id: u64) -> Result<Value, String> {
        let input = self.input.as_mut().expect("configured piped stdin");
        writeln!(input, "{message}")
            .and_then(|_| input.flush())
            .map_err(|_| "音频引擎连接中断。".to_string())?;
        let response = self
            .replies
            .recv_timeout(Duration::from_secs(20))
            .map_err(|err| {
                match err {
                    mpsc::RecvTimeoutError::Timeout => "音频引擎响应超时。",
                    mpsc::RecvTimeoutError::Disconnected => "音频引擎连接中断。",
                }
                .to_string()
            })??;
        if response["id"].as_u64() != Some(id) || response["version"].as_u64() != Some(1) {
            return Err("音频引擎响应的协议或请求编号不匹配。".into());
        }
        Ok(response)
    }
}

fn engine_command() -> Result<Command, String> {
    let executable =
        std::env::current_exe().map_err(|err| format!("无法获取 ClearMic 的路径（{err}）。"))?;
    let installed_engine = executable
        .with_file_name("engine")
        .join("ClearMicEngine.exe");
    if installed_engine.is_file() {
        return Ok(Command::new(installed_engine));
    }
    let root = executable
        .ancestors()
        .skip(1)
        .find(|dir| dir.join("muter/engine_ipc.py").is_file())
        .map(PathBuf::from)
        .ok_or_else(|| "找不到 ClearMic 音频引擎。请使用完整安装包重新安装。".to_string())?;
    let mut command = Command::new(root.join(".venv/Scripts/python.exe"));
    command.args(["-m", "muter.engine_ipc"]).current_dir(root);
    Ok(command)
}

impl Drop for Process {
    fn drop(&mut self) {
        // Closing stdin lets the engine mute, stop and join its audio worker.
        drop(self.input.take());
        let deadline = Instant::now() + Duration::from_secs(5);
        loop {
            match self.child.try_wait() {
                Ok(Some(_)) => return,
                Ok(None) if Instant::now() < deadline => thread::sleep(Duration::from_millis(25)),
                _ => break,
            }
        }
        let _ = self.child.kill();
        let _ = self.child.wait();
    }
}

#[derive(Default)]
pub struct Engine {
    process: Option<Process>,
    next_id: u64,
    closing: bool,
}

impl Engine {
    pub fn shutdown(&mut self) {
        self.closing = true;
        self.process = None;
    }

    pub fn request(&mut self, command: EngineCommand) -> Result<Value, String> {
        if self.closing {
            return Err("ClearMic 正在退出。".into());
        }
        self.next_id += 1;
        let id = self.next_id;
        let message = command.request(id)?;
        if self.process.is_none() {
            self.process = Some(Process::start()?);
        }
        let response = match self.process.as_mut().unwrap().roundtrip(message, id) {
            Ok(response) => response,
            Err(error) => {
                self.process = None;
                return Err(error);
            }
        };
        if let Some(error) = response["error"].as_str() {
            return Err(error.into());
        }
        response
            .get("status")
            .cloned()
            .ok_or_else(|| "音频引擎缺少状态数据。".into())
    }
}
