"use strict";
const $ = (id) => document.getElementById(id);
const PARTY = "party";
const LAUNCHER = "https://github.com/chezz24133/pi-mc-launcher/releases/latest";
const STATUS = { hosting: "Hosting a world", game: "In the game", launcher: "In the launcher", offline: "Offline" };
const SHOWS = { webcam: "Webcam", game: "Shares a screen", world: "A camera in their world", video: "A video" };

let me = { id: "", name: "" }, state = {}, chat = "", socket = null, pause = 2;
let chats = {}, unread = {};
let circle = null, calling = null; // encryption, see secret.js. null: this browser or the server can't
let line = null, members = [], ringing = [], began = 0, spoke = {}, tiles = {};
const callers = new Map(); // who is calling you -> their name

/** make("button", {className: "button", onclick}, "text", child...) Text from others is never read as HTML. */
function make(tag, about, ...inside) {
  const thing = Object.assign(document.createElement(tag), about);
  thing.append(...inside.filter((x) => x !== null && x !== undefined));
  return thing;
}
const button = (label, onclick, kind = "") => make("button", { className: "button " + kind, onclick }, label);

function toast(text) {
  $("toast").textContent = text;
  $("toast").hidden = false;
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => { $("toast").hidden = true; }, 5000);
}

// Connection

function connect() {
  socket = new WebSocket(location.origin.replace(/^http/, "ws") + "/web");
  let turn = Promise.resolve(); // opening a message takes a moment, and the next one must not overtake it
  socket.onmessage = ({ data }) => {
    const message = JSON.parse(data);
    turn = turn.then(() => on[message.t]?.(message)).catch((error) => console.error(error));
  };
  socket.onclose = async ({ reason }) => {
    hangUp();
    for (const who of [...callers.keys()]) noRing(who);
    if (reason === "Sign in") {
      forget();
      await Secret.forget();
      // once: if the server still shows this page after that, something else is wrong
      if (!sessionStorage.again) { sessionStorage.again = "1"; return location.replace("/"); }
      $("status").textContent = "You are logged out. Reload this page.";
      return;
    }
    $("status").textContent = reason || "Not connected. Trying again…";
    if (/banned/.test(reason)) return;
    setTimeout(connect, pause * 1000);
    pause = Math.min(60, pause * 2);
  };
}

function order(kind, data = {}) {
  if (socket.readyState !== WebSocket.OPEN) return toast("Not connected right now."), false;
  socket.send(JSON.stringify({ t: kind, ...data }));
  return true;
}

const on = {
  async welcome(message) {
    me = message;
    pause = 2;
    delete sessionStorage.again;
    $("status").textContent = "Online as " + me.name;
    try { chats = JSON.parse(localStorage["chats-" + me.id] || "{}"); } catch { chats = {}; }
    const mine = message.keys ? await Secret.load() : null;
    circle = mine && new Secret.Circle(mine);
    calling = null;
    if (circle) { circle.start(me.id); order("key", { key: mine.key }); }
  },
  async keys(message) { if (circle) for (const who of await circle.told(message.of)) newDevice(who); drawSafety(); },
  state(message) { state = message; if (circle) circle.party = (state.party || []).map((p) => p.id); draw(); },
  async say(message) {
    if (circle) message = await circle.read(message);
    if (!message) return;
    if (message.fresh) newDevice(message.from);
    const mine = message.from === me.id;
    const where = message.to === PARTY ? PARTY : mine ? message.to : message.from;
    const log = chats[where] = chats[where] || [];
    log.push({ from: message.from, name: message.name, text: message.text + (message.odd ? " (not encrypted)" : ""), at: message.at });
    log.splice(0, log.length - 200);
    keep();
    if (!mine && (where !== chat || document.hidden)) {
      unread[where] = (unread[where] || 0) + 1;
      tell(message.name, message.text, () => open(where));
    }
    if (where === chat) drawChat();
    drawPeople();
  },
  note(message) { toast(message.text); },
  error(message) { toast(message.text); },
  follow(message) { toast(`${message.name}'s party is going to ${message.address || "a world"}. Join from the launcher or the game.`); },
  ring(message) {
    callers.set(message.from, message.name);
    drawRing();
    tell(message.name + " is calling", "", () => { });
  },
  ringless(message) { noRing(message.from); },
  media(message) {
    line?.close();
    began = Date.now();
    calling = circle && new Secret.CallKeys(circle);
    if (calling) order("call_ready", { nonce: calling.nonce });
    line = new Line(message.ticket, {
      picture: paint,
      voice: (who) => { spoke[who || me.id] = Date.now(); },
      problem: toast,
      changed: showing,
      cut: () => setTimeout(() => { if (members.length) { order("hangup"); hangUp(); toast("The call was cut off"); } }, 1500),
    }, calling);
    showing();
  },
  async call_key(message) { await calling?.got(message); },
  async call(message) {
    if (!message.members.length) { if (line) toast("The call is over"); return hangUp(); }
    ({ members, ringing } = message);
    if (calling) for (const who of await calling.update(members, order)) newDevice(who);
    drawCall();
    draw();
  },
};

/** Whoever got into an account could read along with a device of their own. */
function newDevice(who) {
  if (who === me.id) return toast("A new device of yours can read your messages now. If that wasn't you, unlink Discord in the launcher.");
  const friend = (state.friends || []).find((p) => p.id === who);
  const text = `${friend?.name || "Someone in your party"} has a new device. Compare your codes if you want to be sure.`;
  if (friend) { (chats[who] = chats[who] || []).push({ from: who, name: friend.name, text, at: Math.floor(Date.now() / 1000), news: true }); keep(); drawChat(); }
  toast(text);
}

function keep() {
  try { localStorage["chats-" + me.id] = JSON.stringify(chats); } catch { /* full or not allowed: then only until the page closes */ }
}

function forget() {
  for (const key of Object.keys(localStorage)) if (key.startsWith("chats-")) delete localStorage[key];
}

// Notifications of the browser, while the page is not in front

function tell(title, body, click) {
  if (!document.hidden || !("Notification" in window) || Notification.permission !== "granted") return;
  try {
    const note = new Notification(title, { body, icon: "/icon.svg", tag: title });
    note.onclick = () => { window.focus(); note.close(); click(); };
  } catch { /* phones only allow them another way */ }
}

// Friends

function person(p, about, actions, open_) {
  const there = p.status && p.status !== "offline";
  return make(open_ ? "button" : "div", { className: "person" + (open_ && p.id === chat ? " now" : ""), ...(open_ ? { onclick: open_ } : {}) },
    make("i", { className: "dot" + (there ? " on" : "") }),
    make("span", {}, make("b", {}, p.name), make("small", {}, about)),
    open_ && unread[p.id] ? make("em", { className: "new" }, String(unread[p.id])) : null, ...actions);
}
const about = (p) => p.web ? "On the website" : STATUS[p.status] || "Online";
const busy = (who) => [...members, ...ringing].some((p) => p.id === who);

function drawPeople() {
  const list = [], part = (title, rows) => rows.length && list.push(make("h3", {}, title), ...rows);
  part("Requests", (state.requests || []).map((p) => person(p, "Wants to be friends", [
    button("Accept", () => order("accept", { id: p.id })), button("No", () => order("decline", { id: p.id }), "quiet")])));
  part("Invitations", (state.invites || []).map((p) => person(p, "Invites you to a party", [
    button("Join", () => order("enter", { id: p.id })), button("No", () => order("refuse", { id: p.id }), "quiet")])));
  if (state.party?.length) {
    part("Party", [person({ id: PARTY, name: "Party chat", status: "game" }, `${state.party.length} players`, [], () => open(PARTY))]);
  }
  const friends = state.friends || [];
  part("Friends", friends.map((p) => person(p, about(p), [], () => open(p.id))));
  if (state.friends && !friends.length) list.push(make("p", { className: "person" }, "No friends yet. Add someone by their Minecraft name."));
  part("Not answered yet", (state.sent || []).map((p) => person(p, "Asked", [button("Take back", () => order("decline", { id: p.id }), "quiet")])));
  part("Blocked", (state.blocked || []).map((p) => person(p, "", [button("Unblock", () => order("unblock", { id: p.id }), "quiet")])));
  $("people").replaceChildren(...list);
  const count = Object.values(unread).reduce((a, b) => a + b, 0) + (state.requests || []).length;
  document.title = (callers.size ? "📞 " : count ? `(${count}) ` : "") + "PiMC";
}

function drawDash() {
  const online = (state.friends || []).filter((p) => p.status !== "offline"), party = state.party || [], group = state.group || {};
  const leads = party[0]?.id === me.id, cards = [], inParty = new Set(party.map((p) => p.id));
  const card = (title, ...inside) => cards.push(make("div", { className: "card" }, make("h2", {}, title), ...inside));
  card("Online now", ...(online.length ? online.map((p) => person(p, about(p), [
    inParty.has(p.id) ? null : button("Party", () => order("invite", { id: p.id }), "quiet"),
    busy(p.id) ? null : button("Call", () => call(p.id)), button("Text", () => open(p.id), "quiet")])) : [make("p", {}, "None of your friends is online.")]));
  card("Your party", ...(party.length ? party.map((p, i) => person(p, (i ? "Member" : "Leader") + (group.voice?.includes(p.id) ? ", in voice" : ""), [
    p.id === me.id ? button("Leave", () => order("leave"), "quiet") : leads ? button("Remove", () => order("kick", { id: p.id }), "quiet") : null]))
    : [make("p", {}, "You are not in a party. Invite a friend who is online, or open one for everybody.")]),
    party.length ? button(group.voice?.includes(me.id) ? "Leave the voice chat" : "Join the voice chat",
      () => order("voice", { on: !group.voice?.includes(me.id) })) : null,
    !party.length || leads ? button(group.public ? "Make the party private" : "Make the party public",
      () => order("party", { public: !group.public, most: group.most || 4 }), "quiet") : null);
  const parties = state.parties || [];
  if (parties.length) {
    card("Public parties", ...parties.map((p) => person({ ...p, name: p.name + "'s party", status: "game" }, `${p.members} of ${p.most} players`,
      [button("Join", () => order("join", { code: p.code }))])));
  }
  const worlds = (state.worlds || []).filter((w) => w.host !== me.id);
  card("Open worlds", ...worlds.map((w) => person({ name: w.title, status: "game" }, `${w.name}, ${w.players} of ${w.most}, Minecraft ${w.version}`, [])),
    make("p", {}, worlds.length ? "Join them from the launcher or the game." : "Nobody is hosting a world for you right now."));
  card("Your account", make("p", {}, `Minecraft: ${me.name}`), make("p", {}, `Discord: ${state.web?.discord || "not linked"}`),
    "Notification" in window && Notification.permission === "default"
      ? button("Turn on notifications", () => Notification.requestPermission().then(drawDash), "quiet") : null,
    make("a", { className: "button quiet", href: LAUNCHER, target: "_blank", rel: "noopener" }, "Get the launcher"));
  $("dash").replaceChildren(make("h1", {}, `Hi, ${me.name}`), make("p", {}, `${online.length} of ${(state.friends || []).length} friends online`),
    make("div", { className: "cards" }, ...cards));
}

function draw() {
  if (chat && chat !== PARTY && !(state.friends || []).some((p) => p.id === chat) || chat === PARTY && !state.party?.length) chat = "";
  drawPeople();
  drawDash();
  drawChat();
}

// Chat

function open(who) {
  chat = who;
  $("more").open = false;
  drawChat.seen = null;
  delete unread[who];
  draw();
  if (who && !matchMedia("(max-width:760px)").matches) $("write").text.focus();
}

function drawChat() {
  $("chat").hidden = !chat;
  $("dash").hidden = !!chat;
  document.body.classList.toggle("open", !!chat || !!members.length);
  if (!chat) return;
  const friend = (state.friends || []).find((p) => p.id === chat);
  $("with").textContent = friend ? friend.name : "Party chat";
  $("with-status").textContent = friend ? about(friend) : "";
  $("ring").hidden = !friend || friend.status === "offline" || busy(chat);
  $("more").hidden = !friend;
  drawSafety();
  const seen = [chat, chats[chat]?.length, chats[chat]?.at(-1)?.at, chats[chat]?.at(-1)?.text].join();
  if (drawChat.seen === seen) return; // nothing new: it stays where it was scrolled to
  drawChat.seen = seen;
  const key = (m) => new Date(m.at * 1000).toLocaleString([], { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
  const lines = (chats[chat] || []).map((m) => make("p", { className: "bubble" + (m.news ? " news" : m.from === me.id ? " mine" : "") },
    make("small", {}, (chat === PARTY && m.from !== me.id ? m.name + " · " : "") + key(m)), m.text));
  $("log").replaceChildren(...(lines.length ? lines : [make("p", { className: "empty" }, "Nothing here yet. Say hi.")]));
  $("log").scrollTop = $("log").scrollHeight;
}

function drawSafety() {
  if (!chat) return;
  const names = new Map([...(state.friends || []), ...(state.party || [])].map((p) => [p.id, p.name]));
  const safe = !!circle && circle.safe(chat), missing = circle ? circle.missing(chat).map((w) => names.get(w) || "Someone").join(", ") : "";
  $("safety").textContent = safe
    ? "Encrypted" + (missing ? `. ${missing} can't read this: too old a version` : chat === PARTY ? " for your party" : " for the two of you")
    : "Not encrypted" + (missing ? `: ${missing} needs a newer PiMC Launcher` : "");
  $("code").hidden = !safe || chat === PARTY;
}

async function compare() {
  const name = $("with").textContent, [title, about_, numbers] = $("codes").children;
  title.textContent = `Your code with ${name}`;
  about_.textContent = `If ${name} sees the same numbers, in the launcher, the game or here, nobody is in between.`;
  numbers.textContent = await circle.code(chat);
  $("more").open = false;
  $("codes").showModal();
}

// Calls

function call(who) { order("call", { id: who }); }

function hangUp() {
  line?.close();
  line = null;
  members = [];
  ringing = [];
  tiles = {};
  $("tiles").replaceChildren();
  drawCall();
  draw();
}

function showing() {
  if (!line) return;
  order("show", { what: line.shows, mic: line.mic });
  $("mic").textContent = line.mic ? "Mute" : "Unmute";
  $("mic").setAttribute("aria-pressed", line.mic);
  $("webcam").textContent = line.shows === "webcam" ? "Turn off webcam" : "Turn on webcam";
  $("webcam").setAttribute("aria-pressed", line.shows === "webcam");
  $("screen").textContent = line.shows === "game" ? "Stop sharing" : "Share screen";
  $("screen").setAttribute("aria-pressed", line.shows === "game");
}

function drawCall() {
  $("call").hidden = !members.length;
  for (const who of Object.keys(tiles)) if (!members.some((m) => m.id === who)) { tiles[who].box.remove(); delete tiles[who]; }
  for (const m of members) {
    const tile = tiles[m.id] = tiles[m.id] || newTile();
    tile.name.textContent = m.id === me.id ? "You" : m.name;
    tile.about.textContent = [SHOWS[m.shows] || "Voice", m.mic ? "" : "Muted"].filter(Boolean).join(", ");
    tile.canvas.hidden = !m.shows;
  }
}

function newTile() {
  const canvas = make("canvas", { width: WIDTH, height: HEIGHT, hidden: true }), name = make("b", {}), about_ = make("small", {});
  const box = make("div", { className: "tile" }, canvas, name, about_);
  $("tiles").append(box);
  return { box, canvas, name, about: about_ };
}

function paint(who, picture) {
  const tile = tiles[who || me.id];
  if (tile && !document.hidden) tile.canvas.getContext("2d").drawImage(picture, 0, 0);
}

setInterval(() => {
  if (!members.length) return;
  for (const [who, tile] of Object.entries(tiles)) tile.box.classList.toggle("loud", Date.now() - (spoke[who] || 0) < 400);
  const seconds = Math.floor((Date.now() - began) / 1000);
  const clock = `${String(Math.floor(seconds / 60)).padStart(2, "0")}:${String(seconds % 60).padStart(2, "0")}`;
  $("call-title").textContent = `Call ${clock}` + (ringing.length ? `, ringing ${ringing.map((p) => p.name).join(", ")}` : "") + safety();
}, 200);

function safety() {
  const names = calling?.missing.join(", ");
  return !calling || calling.state === "off" ? ", not encrypted" : calling.state === "wait" ? ""
    : calling.state === "on" ? ", encrypted" + (names ? `, ${names} can't hear you` : "") : `, nothing is sent: ${names} lost the encryption`;
}

let bell = null;
function beep() {
  try {
    const context = beep.context = beep.context || new AudioContext();
    for (const [at, pitch] of [[0, 660], [0.22, 880]]) {
      const tone = context.createOscillator(), loud = context.createGain();
      tone.frequency.value = pitch;
      loud.gain.setValueAtTime(0.12, context.currentTime + at);
      loud.gain.exponentialRampToValueAtTime(0.001, context.currentTime + at + 0.2);
      tone.connect(loud).connect(context.destination);
      tone.start(context.currentTime + at);
      tone.stop(context.currentTime + at + 0.2);
    }
  } catch { /* no sound before the first click on the page */ }
}

function drawRing() {
  const first = callers.keys().next().value, box = $("calling");
  if (first) {
    box.querySelector("h2").textContent = callers.get(first) + " is calling";
    if (!box.open) box.showModal();
    if (!bell) { beep(); bell = setInterval(beep, 2000); }
  } else {
    if (box.open) box.close();
    clearInterval(bell);
    bell = null;
  }
  drawPeople();
}

function noRing(who) { callers.delete(who); drawRing(); }

function reply(kind) {
  const who = callers.keys().next().value;
  if (!who) return;
  noRing(who);
  order(kind, { id: who });
}

// Buttons

$("home").onclick = () => open("");
$("back").onclick = () => open("");
$("ring").onclick = () => call(chat);
$("code").onclick = compare;
$("seen").onclick = () => $("codes").close();
$("remove").onclick = () => { if (confirm(`Remove ${$("with").textContent} from your friends?`)) order("remove", { id: chat }); };
$("block").onclick = () => { if (confirm(`Block ${$("with").textContent}? They are not told.`)) order("block", { id: chat }); };
$("yes").onclick = () => reply("answer");
$("no").onclick = () => reply("reject");
$("calling").oncancel = (event) => { event.preventDefault(); reply("reject"); };
$("hangup").onclick = () => { order("hangup"); hangUp(); };
$("mic").onclick = () => line?.setMic(!line.mic);
$("webcam").onclick = () => line?.show(line.shows === "webcam" ? "" : "webcam");
$("screen").onclick = () => line?.show(line.shows === "game" ? "" : "game");
$("out").onclick = () => order("signout");
$("add").onsubmit = (event) => {
  event.preventDefault();
  const name = event.target.name.value.trim();
  if (name && order("add", { name })) event.target.reset();
};
$("write").onsubmit = async (event) => {
  event.preventDefault();
  const text = event.target.text.value.trim();
  if (!text || !chat || socket.readyState !== WebSocket.OPEN) return text && toast("Not connected right now.");
  const to = chat, form = event.target;
  form.reset(); // now: what you type while this one is locked belongs to the next
  order("say", { to, ...(circle ? await circle.say(to, text) : { text }) });
};
document.onvisibilitychange = () => { if (!document.hidden && unread[chat]) { delete unread[chat]; drawPeople(); } };
connect();
