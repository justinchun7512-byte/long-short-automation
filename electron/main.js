const { app, BrowserWindow, dialog } = require("electron");
const { spawn, spawnSync } = require("child_process");
const fs = require("fs");
const http = require("http");
const net = require("net");
const path = require("path");

// ── 단일 인스턴스 ──────────────────────────────────────────
const gotLock = app.requestSingleInstanceLock();
if (!gotLock) {
  app.quit();
}

let mainWindow = null;
let setupWindow = null;
let flaskProcess = null;
let flaskPort = null;
let isQuitting = false;

// ── 패키지/개발 모드 경로 설정 ──────────────────────────────
let resourceDir; // 읽기 전용 리소스 (web/, pipeline/, run_web.py)
let dataDir;     // 쓰기 가능 디렉토리 (output/, input/, settings.json)

if (app.isPackaged) {
  resourceDir = process.resourcesPath;
  dataDir = app.getPath("userData"); // ~/Library/Application Support/영상제작자동화/
} else {
  const PROJECT_ROOT = path.resolve(__dirname, "..");
  resourceDir = PROJECT_ROOT;
  dataDir = PROJECT_ROOT;
}

// ── 공통 환경변수 ──────────────────────────────────────────
function buildEnv() {
  const env = Object.assign({}, process.env, {
    PYTHONUNBUFFERED: "1",
    VIDEO_APP_RESOURCE_DIR: resourceDir,
    VIDEO_APP_DATA_DIR: dataDir,
  });
  if (process.platform === "darwin") {
    env.PATH = `/opt/homebrew/bin:/usr/local/bin:${env.PATH || ""}`;
  }
  return env;
}

// ── 포트 스캔 (AirPlay 5000번 포트 회피) ──────────────────
function findFreePort(start = 15000, end = 15099) {
  return new Promise((resolve, reject) => {
    let current = start;

    function tryPort() {
      if (current > end) {
        reject(new Error(`사용 가능한 포트를 찾을 수 없습니다 (${start}-${end})`));
        return;
      }
      const server = net.createServer();
      server.once("error", () => {
        current++;
        tryPort();
      });
      server.once("listening", () => {
        server.close(() => resolve(current));
      });
      server.listen(current, "127.0.0.1");
    }

    tryPort();
  });
}

// ── Python 확인 ────────────────────────────────────────────
function checkPython() {
  const result = spawnSync("python3", ["--version"], {
    env: buildEnv(),
    timeout: 5000,
  });
  if (result.error || result.status !== 0) return null;
  return (result.stdout || result.stderr).toString().trim();
}

// ── Flask import 확인 (핵심 의존성 확인) ───────────────────
function checkFlaskImport() {
  const result = spawnSync("python3", ["-c", "import flask"], {
    cwd: resourceDir,
    env: buildEnv(),
    timeout: 10000,
  });
  return result.status === 0;
}

// ── 설치 윈도우 ────────────────────────────────────────────
function showSetupWindow() {
  setupWindow = new BrowserWindow({
    width: 540,
    height: 420,
    resizable: false,
    minimizable: false,
    maximizable: false,
    closable: false,
    show: false,
    title: "설치 중...",
    titleBarStyle: "hiddenInset",
    webPreferences: {
      contextIsolation: true,
      nodeIntegration: false,
    },
  });

  setupWindow.loadFile(path.join(__dirname, "setup.html"));

  return new Promise((resolve) => {
    setupWindow.webContents.once("did-finish-load", () => {
      setupWindow.show();
      resolve();
    });
  });
}

function setupExec(js) {
  if (setupWindow && !setupWindow.isDestroyed()) {
    return setupWindow.webContents.executeJavaScript(js).catch(() => {});
  }
}

function updateSetup(status, step) {
  setupExec(`updateStatus(${JSON.stringify(status)})`);
  if (step !== undefined) setupExec(`setStep(${step})`);
}

function appendSetupLog(line) {
  setupExec(`appendLog(${JSON.stringify(line)})`);
}

function closeSetupWindow() {
  if (setupWindow && !setupWindow.isDestroyed()) {
    setupWindow.destroy();
    setupWindow = null;
  }
}

// ── pip 의존성 설치 ────────────────────────────────────────
function installPipDependencies() {
  return new Promise((resolve, reject) => {
    const proc = spawn(
      "python3",
      ["-m", "pip", "install", "-r", path.join(resourceDir, "requirements.txt")],
      {
        cwd: resourceDir,
        env: buildEnv(),
        stdio: ["ignore", "pipe", "pipe"],
      }
    );

    proc.stdout.on("data", (data) => {
      const lines = data.toString().split("\n").filter(Boolean);
      lines.forEach((line) => {
        console.log(`[pip] ${line}`);
        appendSetupLog(line + "\n");
      });
    });

    proc.stderr.on("data", (data) => {
      const lines = data.toString().split("\n").filter(Boolean);
      lines.forEach((line) => {
        console.log(`[pip] ${line}`);
        // pip 진행 메시지는 stderr로 출력됨
        if (!line.includes("WARNING")) {
          appendSetupLog(line + "\n");
        }
      });
    });

    proc.on("exit", (code) => {
      if (code === 0) resolve();
      else reject(new Error(`패키지 설치에 실패했습니다 (코드: ${code})`));
    });

    proc.on("error", (err) => {
      reject(new Error(`pip 실행 오류: ${err.message}`));
    });
  });
}

// ── Flask 서버 실행 ────────────────────────────────────────
function startFlask(port) {
  flaskProcess = spawn(
    "python3",
    [path.join(resourceDir, "run_web.py"), "--port", String(port)],
    {
      cwd: resourceDir,
      env: buildEnv(),
      stdio: ["ignore", "pipe", "pipe"],
    }
  );

  flaskProcess.stdout.on("data", (data) => {
    console.log(`[Flask] ${data.toString().trimEnd()}`);
  });

  flaskProcess.stderr.on("data", (data) => {
    console.error(`[Flask] ${data.toString().trimEnd()}`);
  });

  flaskProcess.on("error", (err) => {
    dialog.showErrorBox(
      "Python 실행 오류",
      `python3를 실행할 수 없습니다.\n\n${err.message}`
    );
    app.quit();
  });

  flaskProcess.on("exit", (code, signal) => {
    console.log(`[Flask] 프로세스 종료 (code=${code}, signal=${signal})`);
    if (!isQuitting && mainWindow && !mainWindow.isDestroyed() && code !== 0 && code !== null) {
      dialog.showErrorBox(
        "Flask 서버 오류",
        `서버가 예기치 않게 종료되었습니다 (코드: ${code}).\n앱을 다시 시작해 주세요.`
      );
      app.quit();
    }
  });
}

// ── 서버 대기 (HTTP 200 확인) ──────────────────────────────
function waitForServer(port, timeout = 30000) {
  return new Promise((resolve, reject) => {
    const deadline = Date.now() + timeout;

    function attempt() {
      if (Date.now() > deadline) {
        reject(new Error(`서버가 ${timeout / 1000}초 내에 시작되지 않았습니다`));
        return;
      }

      const req = http.get(`http://127.0.0.1:${port}/`, (res) => {
        res.resume();
        if (res.statusCode >= 200 && res.statusCode < 400) {
          console.log(`[Electron] Flask 서버 준비 완료 (HTTP ${res.statusCode})`);
          resolve();
        } else {
          // 다른 서비스(AirPlay 등)의 응답일 수 있음 → 재시도
          console.log(`[Electron] HTTP ${res.statusCode} — Flask 대기 중...`);
          setTimeout(attempt, 500);
        }
      });

      req.on("error", () => {
        setTimeout(attempt, 300);
      });

      req.setTimeout(2000, () => {
        req.destroy();
        setTimeout(attempt, 300);
      });
    }

    attempt();
  });
}

// ── 윈도우 생성 ────────────────────────────────────────────
function createWindow(port) {
  const url = `http://127.0.0.1:${port}`;
  let loadRetries = 0;
  const MAX_RETRIES = 5;

  mainWindow = new BrowserWindow({
    width: 1400,
    height: 900,
    minWidth: 1024,
    minHeight: 700,
    show: false,
    title: "영상 제작 자동화",
    webPreferences: {
      preload: path.join(__dirname, "preload.js"),
      contextIsolation: true,
      nodeIntegration: false,
    },
  });

  // 로드 실패 시 재시도
  mainWindow.webContents.on(
    "did-fail-load",
    (_event, errorCode, errorDescription) => {
      console.log(
        `[Electron] 페이지 로드 실패: ${errorDescription} (${errorCode})`
      );
      if (loadRetries < MAX_RETRIES && mainWindow && !mainWindow.isDestroyed()) {
        loadRetries++;
        console.log(
          `[Electron] 재시도 ${loadRetries}/${MAX_RETRIES} (1초 후)...`
        );
        setTimeout(() => {
          if (mainWindow && !mainWindow.isDestroyed()) {
            mainWindow.loadURL(url);
          }
        }, 1000);
      }
    }
  );

  mainWindow.webContents.on("did-finish-load", () => {
    console.log("[Electron] 페이지 로드 완료");
  });

  mainWindow.loadURL(url);

  mainWindow.once("ready-to-show", () => {
    console.log("[Electron] 윈도우 표시");
    mainWindow.show();
  });

  mainWindow.on("closed", () => {
    mainWindow = null;
  });
}

// ── Flask 프로세스 종료 ────────────────────────────────────
function killFlask() {
  return new Promise((resolve) => {
    if (!flaskProcess || flaskProcess.killed) {
      resolve();
      return;
    }

    const pid = flaskProcess.pid;
    console.log(`[Electron] Flask 프로세스 종료 중 (PID: ${pid})...`);

    flaskProcess.once("exit", () => {
      resolve();
    });

    flaskProcess.kill("SIGTERM");

    // 3초 후에도 살아있으면 SIGKILL
    setTimeout(() => {
      try {
        process.kill(pid, 0);
        console.log("[Electron] SIGKILL 전송");
        flaskProcess.kill("SIGKILL");
      } catch {
        // 이미 종료됨
      }
      resolve();
    }, 3000);
  });
}

// ── 앱 라이프사이클 ────────────────────────────────────────
app.on("second-instance", () => {
  if (mainWindow) {
    if (mainWindow.isMinimized()) mainWindow.restore();
    mainWindow.focus();
  }
});

app.on("window-all-closed", async () => {
  isQuitting = true;
  await killFlask();
  app.quit();
});

app.whenReady().then(async () => {
  try {
    // ── Step 0: 쓰기 가능 디렉토리 초기화 ─────────────────
    for (const sub of ["output", "input", "input/uploads"]) {
      const dir = path.join(dataDir, sub);
      if (!fs.existsSync(dir)) fs.mkdirSync(dir, { recursive: true });
    }

    // ── Step 1: Python 확인 ───────────────────────────────
    const pythonVersion = checkPython();
    if (!pythonVersion) {
      const { response } = await dialog.showMessageBox({
        type: "error",
        title: "Python 3 필요",
        message: "Python 3가 설치되어 있지 않습니다.",
        detail:
          "이 앱을 실행하려면 Python 3가 필요합니다.\n\n" +
          "설치 방법:\n" +
          "1. start.command 파일을 더블클릭하면 자동으로 설치됩니다.\n" +
          "2. 또는 https://python.org 에서 직접 다운로드하세요.",
        buttons: ["확인"],
      });
      app.quit();
      return;
    }

    console.log(`[Electron] ${pythonVersion}`);

    // ── Step 2: 의존성 확인 / 설치 ────────────────────────
    if (!checkFlaskImport()) {
      const { response } = await dialog.showMessageBox({
        type: "question",
        title: "Python 패키지 설치 필요",
        message: "필요한 Python 패키지가 설치되어 있지 않습니다.",
        detail:
          "앱 실행에 필요한 패키지를 지금 설치하시겠습니까?\n" +
          "(flask, openai, google-genai 등)\n\n" +
          "인터넷 연결이 필요하며, 1~2분 정도 소요됩니다.",
        buttons: ["설치", "취소"],
        defaultId: 0,
        cancelId: 1,
      });

      if (response === 1) {
        app.quit();
        return;
      }

      // 설치 윈도우 표시
      await showSetupWindow();
      updateSetup("Python 패키지 확인 중...", 0);

      try {
        updateSetup("Python 패키지 설치 중...", 1);
        appendSetupLog("$ pip install -r requirements.txt\n\n");
        await installPipDependencies();

        updateSetup("설치 확인 중...", 2);

        if (!checkFlaskImport()) {
          closeSetupWindow();
          dialog.showErrorBox(
            "설치 실패",
            "패키지 설치 후에도 Flask를 불러올 수 없습니다.\n\n" +
              "터미널에서 아래 명령어를 직접 실행해 보세요:\n" +
              "  python3 -m pip install -r requirements.txt"
          );
          app.quit();
          return;
        }

        appendSetupLog("\n✓ 모든 패키지가 설치되었습니다.\n");
        updateSetup("설치 완료! 앱을 시작합니다...", 2);
        await setupExec("setProgress(100)");

        // 잠시 완료 상태를 보여준 후 진행
        await new Promise((r) => setTimeout(r, 1000));
      } catch (err) {
        closeSetupWindow();
        dialog.showErrorBox(
          "패키지 설치 실패",
          `${err.message}\n\n` +
            "터미널에서 아래 명령어를 직접 실행해 보세요:\n" +
            "  python3 -m pip install -r requirements.txt"
        );
        app.quit();
        return;
      }
    }

    // ── Step 3: Flask 서버 시작 ───────────────────────────
    if (setupWindow && !setupWindow.isDestroyed()) {
      updateSetup("서버 시작 중...", 2);
    }

    flaskPort = await findFreePort();
    console.log(`[Electron] 포트 ${flaskPort} 사용`);

    startFlask(flaskPort);
    await waitForServer(flaskPort);

    // ── Step 4: 메인 윈도우 ──────────────────────────────
    closeSetupWindow();
    createWindow(flaskPort);
  } catch (err) {
    closeSetupWindow();
    dialog.showErrorBox("시작 오류", err.message);
    isQuitting = true;
    await killFlask();
    app.quit();
  }
});
