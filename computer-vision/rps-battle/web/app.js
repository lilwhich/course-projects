const ICON = { rock: "✊", scissors: "✌️", paper: "✋", none: "—" };
const COLOR = { rock: "#ff6b6b", scissors: "#5c9bff", paper: "#3ddc97", none: "#78829c" };
const RING_LEN = 326.7;

const $ = (id) => document.getElementById(id);
const el = {
  round: $("roundNum"), status: $("statusTag"),
  addrChip: $("addrChip"), addrText: $("addrText"),
  myName: $("myName"), myScore: $("myScore"), myHand: $("myHand"),
  peerName: $("peerName"), peerScore: $("peerScore"), peerHand: $("peerHand"),
  peerState: $("peerState"), live: $("liveBadge"), camMask: $("camMask"),
  ringWrap: $("ringWrap"), ringFg: $("ringFg"), ringNum: $("ringNum"),
  verdict: $("verdict"), toast: $("toast"),
  btn: $("readyBtn"), quit: $("quitBtn"),
  cardMe: $("cardMe"), cardPeer: $("cardPeer"),
  video: $("video"),
};

let st = null;
let recvAt = 0;
let camBad = 0;
let sock = null;
const prev = { me: null, peer: null };

/* ---------------- 连接 ---------------- */

function connect() {
  sock = new WebSocket(`ws://${location.host}/ws`);
  sock.onmessage = (ev) => {
    let d;
    try { d = JSON.parse(ev.data); } catch { return; }
    if (d.t === "state") {
      st = d.s;
      recvAt = performance.now();
      render();
    }
  };
  sock.onclose = () => setTimeout(connect, 800);
  sock.onerror = () => { try { sock.close(); } catch {} };
}

function wsSend(obj) {
  if (sock && sock.readyState === WebSocket.OPEN) sock.send(JSON.stringify(obj));
}

/* ---------------- 渲染 ---------------- */

function labelOf(g) {
  return { rock: "石头", scissors: "剪刀", paper: "布" }[g] || "未识别";
}

function setHand(node, side, gesture) {
  if (!gesture) {
    node.textContent = "—";
    node.classList.add("dim");
    node.style.color = "";
    prev[side] = null;
    return;
  }
  node.textContent = ICON[gesture] ?? "—";
  node.classList.toggle("dim", gesture === "none");
  node.style.color = COLOR[gesture] ?? "";
  if (prev[side] !== gesture) {
    node.classList.remove("pop");
    void node.offsetWidth;
    node.classList.add("pop");
    prev[side] = gesture;
  }
}

function render() {
  const s = st;
  if (!s) return;

  el.round.textContent = s.round;
  el.myName.textContent = s.me.name;
  el.peerName.textContent = s.peer.name;
  el.myScore.textContent = s.me.score;
  el.peerScore.textContent = s.peer.score;
  el.status.textContent = s.connected ? "对战进行中" : "待接入";
  el.status.className = "status " + (s.connected ? "on" : "off");

  /* 主机把自己的地址亮在顶栏，对面照抄即可 */
  if (s.advertise) {
    el.addrChip.hidden = false;
    el.addrText.textContent = `${s.advertise.ip}:${s.advertise.port}`;
  } else {
    el.addrChip.hidden = true;
  }

  el.toast.textContent = s.toast || "";

  /* 摄像头遮罩：持续 2.5 秒无画面才提示，避免启动瞬间闪一下 */
  if (!s.camOk) {
    if (++camBad > 25) {
      el.camMask.hidden = false;
      el.camMask.firstElementChild.textContent =
        s.camError ? s.camError : "摄像头正在启动…";
    }
  } else if (s.camFrozen) {
    camBad = 0;
    el.camMask.hidden = false;
    el.camMask.firstElementChild.textContent =
      "画面一直不动，相机可能被系统禁用\n设置 → 隐私和安全性 → 相机 → 允许桌面应用访问";
  } else {
    camBad = 0;
    el.camMask.hidden = true;
  }

  /* 手势：对手在定格之前一律不显示 */
  let gMe = null, gPeer = null;
  if (s.phase === "countdown") {
    gMe = s.live && s.live !== "none" ? s.live : null;
  } else if (s.phase === "locked") {
    gMe = s.me.choice || null;
  } else if (s.phase === "reveal" && s.result) {
    gMe = s.result.me;
    gPeer = s.result.peer;
  }
  setHand(el.myHand, "me", gMe);
  setHand(el.peerHand, "peer", gPeer);

  /* 倒计时环 */
  const inCd = s.phase === "countdown";
  el.ringWrap.classList.toggle("show", inCd);
  if (!inCd) el.ringNum.textContent = "";

  /* 结果 */
  const r = s.result;
  let vClass = "", vText = "";
  if (s.phase === "reveal" && r) {
    if (r.winner === "me") { vText = "你赢了"; vClass = "win"; }
    else if (r.winner === "peer") { vText = "你输了"; vClass = "lose"; }
    else if (r.winner === "draw") { vText = "平局"; vClass = "draw"; }
    else { vText = "双方未出手"; vClass = "draw"; }
  }
  el.verdict.textContent = vText;
  el.verdict.className = "verdict" + (vText ? " show " + vClass : "");

  const reveal = s.phase === "reveal" && r;
  el.cardMe.className = "player" +
    (reveal ? (r.winner === "me" ? " win" : r.winner === "peer" ? " lose" : "") : "");
  el.cardPeer.className = "player" +
    (reveal ? (r.winner === "peer" ? " win" : r.winner === "me" ? " lose" : "") : "");

  el.peerState.textContent = !s.connected ? "未连接"
    : s.phase === "countdown" ? "出拳中…"
    : (s.phase === "locked" || s.phase === "reveal") ? "已定格"
    : s.peer.ready ? "已准备" : "等待准备";

  /* 按钮 */
  const canReady = s.connected && s.phase === "lobby";
  el.btn.disabled = !canReady;
  if (s.phase === "countdown") el.btn.textContent = "出拳中…";
  else if (s.phase === "locked") el.btn.textContent = "判定中…";
  else if (s.phase === "reveal") el.btn.textContent = "本回合结束";
  else if (!s.connected) el.btn.textContent = "等待对手";
  else el.btn.textContent = s.me.ready ? "取消准备" : "准备好了";
  el.btn.classList.toggle("armed", !!s.me.ready && canReady);

  el.live.textContent = !s.camOk ? "无画面"
    : s.live && s.live !== "none" ? labelOf(s.live) : "未识别";
  el.live.style.color = COLOR[s.live] ?? "";
}

/* ---------------- 倒计时动画 ---------------- */

function tick() {
  if (st && st.phase === "countdown") {
    const total = st.countdownTotalMs || 3000;
    const remain = Math.max(0, st.countdownMs - (performance.now() - recvAt));
    const ratio = Math.max(0, Math.min(1, remain / total));
    el.ringFg.style.strokeDashoffset = String(RING_LEN * (1 - ratio));
    el.ringFg.style.stroke = ratio > 0.34 ? "#ff6b6b" : "#ffd166";
    el.ringNum.textContent = remain <= 0 ? "GO" : String(Math.ceil(remain / 1000));
  }
  requestAnimationFrame(tick);
}

/* ---------------- 交互 ---------------- */

el.btn.addEventListener("click", () => {
  if (!st || el.btn.disabled) return;
  wsSend({ t: "ready" });
});

el.addrChip.addEventListener("click", async () => {
  const label = el.addrChip.querySelector("span");
  try {
    await navigator.clipboard.writeText(el.addrText.textContent);
    label.textContent = "已复制";
  } catch {
    label.textContent = "复制失败";
  }
  setTimeout(() => { label.textContent = "对方填"; }, 1200);
});

el.quit.addEventListener("click", async () => {
  el.quit.textContent = "已退出";
  el.quit.disabled = true;
  try { await fetch("/quit", { method: "POST" }); } catch {}
  setTimeout(() => {
    document.body.innerHTML =
      '<div style="height:100%;display:grid;place-items:center;color:#78829c;' +
      'font-family:Microsoft YaHei UI;font-size:15px">程序已退出，可直接关闭此页</div>';
  }, 300);
});

el.video.addEventListener("error", () => {
  setTimeout(() => { el.video.src = "/video?t=" + Date.now(); }, 1500);
});

connect();
requestAnimationFrame(tick);
