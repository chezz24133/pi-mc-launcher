"use strict";
// Locks messages and calls so that only the players in them can read them. The same as the launcher's secret.py, which explains it.
// The private key never leaves this browser, and no page can read it. But this file itself comes from the server.
const Secret = (() => {
  const LOCKED = 16, HEAD = 9, MARK = 16, SWITCH = 700, PARTY = "party";
  const UNSEEN = /[\x00-\x1f\x7f-\x9f\u00a7\u200b-\u200f\u2028-\u202e\u2060-\u2069\ufeff]/g;
  const subtle = globalThis.crypto?.subtle, EC = { name: "ECDH", namedCurve: "P-256" };
  const utf8 = (text) => new TextEncoder().encode(text);
  const hex = (data) => Array.from(data, (b) => b.toString(16).padStart(2, "0")).join("");
  const unhex = (text) => Uint8Array.from(text.match(/../g), (b) => parseInt(b, 16));
  const random = (size) => crypto.getRandomValues(new Uint8Array(size));
  const text = (data) => { let all = ""; for (const b of data) all += String.fromCharCode(b); return btoa(all); };
  const bytes = (from, size) => {
    const data = Uint8Array.from(atob(String(from)), (c) => c.charCodeAt(0));
    if (size && data.length !== size) throw new Error("Wrong size");
    return data;
  };
  const join = (...parts) => {
    const all = new Uint8Array(parts.reduce((n, p) => n + p.length, 0));
    let at = 0;
    for (const p of parts) { all.set(p, at); at += p.length; }
    return all;
  };
  const sha = async (...parts) => new Uint8Array(await subtle.digest("SHA-256", join(...parts)));
  const id = async (key) => hex((await sha(bytes(key, 65))).subarray(0, 8));
  const open = (key) => subtle.importKey("raw", bytes(key, 65), EC, true, []);
  const agree = async (mine, theirs) => new Uint8Array(await subtle.deriveBits({ name: "ECDH", public: await open(theirs) }, mine, 256));
  const aes = (key, use) => subtle.importKey("raw", key, "AES-GCM", false, [use]);
  const gcm = (additionalData, iv = new Uint8Array(12)) => ({ name: "AES-GCM", iv, additionalData });
  const encrypt = async (key, data, about) => new Uint8Array(await subtle.encrypt(gcm(about), await aes(key, "encrypt"), data));
  const decrypt = async (key, data, about) => new Uint8Array(await subtle.decrypt(gcm(about), await aes(key, "decrypt"), data));

  async function wrapKey(point, one, two, sender, receiver) {
    const base = await subtle.importKey("raw", join(one, two), "HKDF", false, ["deriveBits"]);
    const info = utf8(`pimc wrap 1|${sender}|${receiver}`);
    return new Uint8Array(await subtle.deriveBits({ name: "HKDF", hash: "SHA-256", salt: point, info }, base, 256));
  }

  /** pair: of this browser, {private, key}. */
  async function lock(pair, data, about, devices) {
    const fresh = await subtle.generateKey(EC, false, ["deriveBits"]);
    const point = new Uint8Array(await subtle.exportKey("raw", fresh.publicKey)), inner = random(32);
    const inside = await encrypt(inner, data, utf8(about)), seal = await sha(utf8(about + "|"), inside), k = {};
    await Promise.all([...new Set(devices)].map(async (device) => {
      const wrap = await wrapKey(point, await agree(fresh.privateKey, device), await agree(pair.private, device), pair.key, device);
      k[await id(device)] = text(await encrypt(wrap, inner, seal));
    }));
    return { v: 1, p: pair.key, e: text(point), c: text(inside), k };
  }

  async function unlock(pair, box, about) {
    const locked = box?.v === 1 && box.k?.[await id(pair.key)];
    if (!locked) throw new Error("Not for this device");
    const inside = bytes(box.c), seal = await sha(utf8(about + "|"), inside);
    const wrap = await wrapKey(bytes(box.e, 65), await agree(pair.private, box.e), await agree(pair.private, box.p), box.p, pair.key);
    return decrypt(await decrypt(wrap, bytes(locked, 48), seal), inside, utf8(about));
  }

  async function code(one, ones, other, others) {
    const side = (who, keys) => who + ":" + [...new Set(keys)].sort().join(",");
    const sides = one < other ? [side(one, ones), side(other, others)] : [side(other, others), side(one, ones)];
    const all = await sha(utf8("pimc code 1|" + sides.join("|")));
    return Array.from({ length: 6 }, (_, i) =>
      String(all.subarray(i * 5, i * 5 + 5).reduce((n, b) => n * 256 + b, 0) % 100000).padStart(5, "0")).join(" ");
  }

  async function make() {
    const pair = await subtle.generateKey(EC, false, ["deriveBits"]);
    return { private: pair.privateKey, key: text(new Uint8Array(await subtle.exportKey("raw", pair.publicKey))) };
  }

  // This browser's own key

  const shelf = (mode, work) => new Promise((done, failed) => {
    const asked = indexedDB.open("secret", 1);
    asked.onupgradeneeded = () => asked.result.createObjectStore("keys");
    asked.onerror = () => failed(asked.error);
    asked.onsuccess = () => {
      const job = asked.result.transaction("keys", mode), answer = work(job.objectStore("keys"));
      job.oncomplete = () => { asked.result.close(); done(answer.result); };
      job.onerror = job.onabort = () => failed(job.error);
    };
  });

  async function load() {
    if (!subtle) return null;
    try {
      const old = await shelf("readonly", (keys) => keys.get("mine"));
      if (old) return old;
      const mine = await make();
      await shelf("readwrite", (keys) => keys.put(mine, "mine"));
      return mine;
    } catch { // a private window, perhaps. Then it is only for as long as the page is open
      return make().catch(() => null);
    }
  }
  const forget = () => shelf("readwrite", (keys) => keys.delete("mine")).catch(() => { });

  /** Who has which keys, as in secret.py. */
  class Circle {
    constructor(pair) { this.pair = pair; this.me = ""; this.now = {}; this.party = []; this.read_ = new Set(); this.known = {}; }

    start(me) {
      this.me = me;
      try { this.known = JSON.parse(localStorage["chats-keys-" + me] || "{}"); } catch { this.known = {}; }
    }

    save() { try { localStorage["chats-keys-" + this.me] = JSON.stringify(this.known); } catch { /* until the page closes, then */ } }

    add(who, keys) {
      const before = this.known[who] || [], fresh = keys.filter((k) => !before.includes(k));
      if (fresh.length) this.known[who] = [...before, ...fresh].slice(-24);
      return before.length > 0 && fresh.some((k) => k !== this.pair.key);
    }

    async told(of) {
      const now = {};
      for (const [who, keys] of Object.entries(of)) {
        now[who] = [];
        for (const key of Array.isArray(keys) ? keys : []) await open(key).then(() => now[who].push(key), () => { });
      }
      this.now = now;
      const news = Object.keys(now).filter((who) => this.add(who, now[who]));
      this.save();
      return news;
    }

    keys(who) { return this.now[who]?.length ? this.now[who] : this.known[who] || []; }
    others(chat) { return chat === PARTY ? this.party.filter((w) => w !== this.me) : [chat]; }
    missing(chat) { return this.others(chat).filter((w) => !this.keys(w).length); }
    safe(chat) { const others = this.others(chat); return !others.length || this.missing(chat).length < others.length; }
    code(who) { return code(this.me, [...(this.now[this.me] || []), this.pair.key], who, this.keys(who)); }

    async say(to, words) {
      if (!this.safe(to)) return { text: words };
      const devices = [...this.others(to), this.me].flatMap((w) => this.keys(w)).concat(this.pair.key);
      const inside = { text: words, id: hex(random(8)), at: Math.floor(Date.now() / 1000) };
      return { box: await lock(this.pair, utf8(JSON.stringify(inside)), `say|${this.me}|${to}`, devices) };
    }

    /** The message with its text, or null if it came twice. fresh: its sender has a new device. */
    async read(message) {
      const { box, ...plain } = message;
      if (!box) return { ...plain, safe: false, odd: message.from !== this.me && this.keys(message.from).length > 0 };
      let inside;
      try {
        inside = JSON.parse(new TextDecoder().decode(await unlock(this.pair, box, `say|${message.from}|${message.to}`)));
      } catch {
        return { ...plain, text: "(A message that this device can't read)", safe: false, broken: true };
      }
      if (this.read_.has(inside.id)) return null;
      this.read_.add(inside.id);
      const fresh = this.add(message.from, [box.p]);
      this.save();
      return { ...plain, text: String(inside.text).replace(UNSEEN, "").trim().slice(0, 256), safe: true, fresh };
    }
  }

  /** One call, as in secret.py. */
  class CallKeys {
    constructor(circle) {
      Object.assign(this, { circle, nonce: hex(random(16)), state: "wait", missing: [], signature: "", mine: [], number: -1, count: 0, theirs: {} });
    }

    async update(members, send) {
      const { circle } = this, others = members.filter((m) => m.id !== circle.me), keyed = others.filter((m) => m.key);
      this.missing = others.filter((m) => !m.key).map((m) => m.name);
      if (!keyed.length) {
        this.state = !others.length ? "wait" : others.some((m) => circle.keys(m.id).length) ? "blocked" : "off";
        this.signature = "";
        return [];
      }
      const ready = keyed.filter((m) => m.nonce), signature = ready.map((m) => [m.id, m.key, m.nonce].join()).sort().join("|");
      for (const who of Object.keys(this.theirs)) if (!ready.some((m) => m.id === who)) delete this.theirs[who];
      if (!ready.length) { this.state = "wait"; return []; }
      if (signature === this.signature) { this.state = "on"; return []; }
      this.signature = signature;
      const number = this.number = (this.number + 1) % 256, raw = random(32), fresh = [];
      this.mine = [...this.mine.slice(-1), { number, key: await aes(raw, "encrypt"), from: Date.now() + (this.mine.length ? SWITCH : 0) }];
      this.state = "on";
      for (const m of ready) {
        try {
          const inside = utf8(JSON.stringify({ key: text(raw), number }));
          const box = await lock(circle.pair, inside, `call|${circle.me}|${m.id}|${m.nonce}`, [m.key]);
          if (circle.add(m.id, [m.key])) fresh.push(m.id);
          send("call_key", { id: m.id, box });
        } catch { /* not a key */ }
      }
      return fresh;
    }

    async got({ from, box }) {
      try {
        const inside = JSON.parse(new TextDecoder().decode(await unlock(this.circle.pair, box, `call|${from}|${this.circle.me}|${this.nonce}`)));
        const keys = this.theirs[from] = this.theirs[from] || new Map();
        if (keys.has(inside.number)) return;
        keys.set(inside.number, { key: await aes(bytes(inside.key, 32), "decrypt"), last: -1 });
        if (keys.size > 3) keys.delete(keys.keys().next().value);
      } catch { /* for another call */ }
    }

    /** A whole packet, or null while it would not be safe to send one. */
    async lock(kind, data) {
      if (this.state === "off") return join([kind], data);
      if (this.state !== "on") return null;
      if (this.mine.length > 1 && Date.now() >= this.mine[1].from) { this.mine.shift(); this.count = 0; }
      const { number, key } = this.mine[0], iv = new Uint8Array(12), head = [kind + LOCKED, number];
      new DataView(iv.buffer).setBigUint64(4, BigInt(++this.count));
      const inside = await subtle.encrypt(gcm(join(head, unhex(this.circle.me)), iv), key, data);
      return join(head, iv.subarray(4), new Uint8Array(inside));
    }

    /** {kind, data}, or null if it isn't what it should be. */
    async unlock(who, kind, data) {
      if (kind < LOCKED) return this.state === "off" ? { kind, data } : null;
      const entry = data.length > HEAD + MARK && this.theirs[who]?.get(data[0]);
      if (!entry) return null;
      const iv = join(new Uint8Array(4), data.subarray(1, HEAD)), count = Number(new DataView(iv.buffer).getBigUint64(4));
      if (count <= entry.last) return null;
      try {
        const inside = await subtle.decrypt(gcm(join([kind, data[0]], unhex(who)), iv), entry.key, data.subarray(HEAD));
        entry.last = count;
        return { kind: kind - LOCKED, data: new Uint8Array(inside) };
      } catch { return null; }
    }
  }

  return { LOCKED, possible: !!subtle, load, forget, make, lock, unlock, code, Circle, CallKeys };
})();
