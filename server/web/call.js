"use strict";
// One call: your microphone, webcam or screen, and what the others send. The launcher has the same in calls.py
const WIDTH = 320, HEIGHT = 180, VOICE = 1, PICTURE = 2, VIDEO_SOUND = 3;
const RATES = { [VOICE]: 16000, [VIDEO_SOUND]: 24000 };
const LOUD = 260, HOLD = 12, GOOD_SIZE = 9000, BIGGEST = 60000;

/** Width and height, before a picture from someone else is unpacked. */
function jpegSize(data) {
  let at = data[0] === 0xff && data[1] === 0xd8 ? 2 : data.length;
  while (at + 9 < data.length && data[at] === 0xff) {
    if (data[at + 1] >= 0xc0 && data[at + 1] <= 0xc2) return [data[at + 7] << 8 | data[at + 8], data[at + 5] << 8 | data[at + 6]];
    at += 2 + (data[at + 2] << 8 | data[at + 3]);
  }
  return [0, 0];
}

class Line {
  /** keys: encrypts what goes out and comes in. on: picture(who, bitmap), voice(who), problem(text), changed(), cut(). who is "" for yourself. */
  constructor(ticket, on, keys) {
    this.on = on;
    this.keys = keys; // null: the server is too old for encryption
    this.sending = this.taking = Promise.resolve(); // one after the other, or they would overtake each other
    this.mic = true;
    this.shows = "";
    this.over = false;
    this.speakers = new Map();
    this.coder = { value: 0, index: 0 };
    this.hold = 0;
    this.quality = 0.6;
    this.canvas = Object.assign(document.createElement("canvas"), { width: WIDTH, height: HEIGHT });
    this.video = Object.assign(document.createElement("video"), { muted: true, playsInline: true });
    this.socket = new WebSocket(location.origin.replace(/^http/, "ws") + "/media");
    this.socket.binaryType = "arraybuffer";
    this.socket.onopen = () => this.socket.send(ticket);
    this.socket.onmessage = ({ data }) => typeof data !== "string" && this.arrived(new Uint8Array(data));
    this.socket.onclose = () => { if (!this.over) { this.close(); on.cut(); } };
    this.ready = this.open();
  }

  async open() {
    try {
      this.context = new AudioContext();
      await this.context.audioWorklet.addModule("/sound.js");
      if (this.over) return this.context.close();
      this.context.resume();
      this.ear = new AudioWorkletNode(this.context, "microphone", { numberOfOutputs: 1 });
      this.ear.port.onmessage = ({ data }) => { this.heard(data); this.film(); };
      this.ear.connect(this.context.destination); // it is silent, but unconnected parts don't run
    } catch (error) {
      return this.on.problem("This browser can't play the sound of calls: " + error.message);
    }
    try {
      const voice = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true } });
      if (this.over) return stop(voice);
      this.voice = voice;
      this.context.createMediaStreamSource(voice).connect(this.ear);
    } catch {
      this.mic = false;
      this.on.problem("No microphone. Allow it for this page, then call again. You can still listen.");
      this.on.changed();
    }
  }

  close() {
    this.over = true;
    this.socket.close();
    stop(this.voice);
    stop(this.stream);
    for (const speaker of this.speakers.values()) speaker.port.postMessage(null);
    if (this.context && this.context.state !== "closed") this.context.close();
  }

  // What you send

  setMic(on) {
    if (on && !this.voice) return this.on.problem("This page has no microphone. Allow it, then call again.");
    this.mic = on;
    this.on.changed();
  }

  /** what: "webcam", "game" for the screen, or "" for nothing. */
  async show(what) {
    stop(this.stream);
    this.stream = null;
    this.shows = "";
    if (what) {
      try {
        const size = { width: { ideal: 640 }, height: { ideal: 360 }, frameRate: { ideal: 20 } };
        const stream = what === "webcam"
          ? await navigator.mediaDevices.getUserMedia({ video: size })
          : await navigator.mediaDevices.getDisplayMedia({ video: { frameRate: { ideal: 20 } } });
        if (this.over) return stop(stream);
        stop(this.stream); // of a second click meanwhile
        this.stream = stream;
        stream.getVideoTracks()[0].onended = () => this.stream === stream && this.show("");
        this.video.srcObject = stream;
        await this.video.play();
        this.shows = what;
      } catch (error) {
        if (this.stream) { stop(this.stream); this.stream = null; }
        if (this.over) return;
        this.on.problem(what === "webcam" ? "The webcam didn't start. Is it allowed for this page?" : "Nothing is shared.");
      }
    }
    if (!this.over) this.on.changed();
  }

  heard(samples) {
    if (!this.mic || !this.voice) return;
    let sum = 0;
    for (const s of samples) sum += s * s;
    this.hold = Math.sqrt(sum / samples.length) > LOUD ? HOLD : this.hold - 1;
    if (this.hold > 0) {
      this.send(VOICE, Adpcm.encode(this.coder, samples));
      this.on.voice("");
    }
  }

  film() {
    const now = performance.now(), wide = this.video.videoWidth, high = this.video.videoHeight;
    if (!this.shows || this.filming || !wide || now - (this.filmed || 0) < 45) return;
    this.filming = true;
    this.filmed = now;
    // A webcam fills the picture, a screen is shown whole
    const scale = (this.shows === "webcam" ? Math.max : Math.min)(WIDTH / wide, HEIGHT / high);
    const brush = this.canvas.getContext("2d", { alpha: false });
    brush.fillRect(0, 0, WIDTH, HEIGHT);
    brush.drawImage(this.video, (WIDTH - wide * scale) / 2, (HEIGHT - high * scale) / 2, wide * scale, high * scale);
    this.on.picture("", this.canvas);
    this.canvas.toBlob(async (blob) => {
      try {
        if (!blob) return;
        const change = blob.size > GOOD_SIZE ? -0.05 : blob.size < GOOD_SIZE * 0.7 ? 0.02 : 0;
        this.quality = Math.max(0.2, Math.min(0.85, this.quality + change));
        // late pictures are worthless
        if (blob.size < BIGGEST && this.socket.bufferedAmount < 40000) this.send(PICTURE, new Uint8Array(await blob.arrayBuffer()));
      } finally {
        this.filming = false;
      }
    }, "image/jpeg", this.quality);
  }

  send(kind, data) {
    if (this.over || this.socket.readyState !== WebSocket.OPEN) return;
    this.sending = this.sending.then(async () => {
      const packet = this.keys ? await this.keys.lock(kind, data) : Uint8Array.of(kind, ...data);
      if (packet && !this.over && this.socket.readyState === WebSocket.OPEN) this.socket.send(packet);
    }).catch(() => { });
  }

  // What arrives

  arrived(packet) {
    if (packet.length < 21) return;
    const who = Array.from(packet.subarray(0, 16), (b) => b.toString(16).padStart(2, "0")).join("");
    this.taking = this.taking.then(async () => {
      const found = this.keys ? await this.keys.unlock(who, packet[16], packet.subarray(17)) : { kind: packet[16], data: packet.subarray(17) };
      if (found && !this.over) this.take(who, found.kind, found.data);
    }).catch(() => { });
  }

  take(who, kind, data) {
    if (kind === PICTURE) {
      const [wide, high] = jpegSize(data);
      if (data.length > BIGGEST || wide !== WIDTH || high !== HEIGHT) return;
      createImageBitmap(new Blob([data], { type: "image/jpeg" })).then((picture) => {
        if (!this.over) this.on.picture(who, picture);
        picture.close();
      }, () => { }); // a broken one; the next follows
    } else if (RATES[kind] && data.length <= 1200) {
      if (kind === VOICE) this.on.voice(who);
      this.speaker(who + kind, RATES[kind])?.port.postMessage(Adpcm.decode(data));
    }
  }

  speaker(key, rate) {
    if (!this.ear) return null; // the sound is not ready yet
    let speaker = this.speakers.get(key);
    if (!speaker) {
      speaker = new AudioWorkletNode(this.context, "speaker", { numberOfInputs: 0, outputChannelCount: [2], processorOptions: { rate } });
      speaker.connect(this.context.destination);
      this.speakers.set(key, speaker);
    }
    return speaker;
  }
}

function stop(stream) {
  for (const track of stream ? stream.getTracks() : []) track.stop();
}
