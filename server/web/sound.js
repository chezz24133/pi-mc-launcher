"use strict";
// Runs on the browser's sound thread
class Microphone extends AudioWorkletProcessor {
  constructor() {
    super();
    this.packet = new Int16Array(640); // 40 ms at 16 kHz
    this.size = 0;
    this.step = 16000 / sampleRate;
    this.sum = this.count = this.phase = 0;
  }

  // Without a microphone it still sends silence: that keeps the time for the pictures, also while the tab is hidden
  process([input]) {
    const sound = input[0];
    for (let i = 0; i < 128; i++) {
      this.sum += sound ? sound[i] : 0;
      this.count++;
      this.phase += this.step;
      if (this.phase >= 1) {
        this.phase -= 1;
        this.packet[this.size++] = Math.max(-1, Math.min(1, this.sum / this.count)) * 32767;
        this.sum = this.count = 0;
        if (this.size === 640) {
          this.port.postMessage(this.packet.slice());
          this.size = 0;
        }
      }
    }
    return true;
  }
}

class Speaker extends AudioWorkletProcessor {
  constructor(options) {
    super();
    this.step = options.processorOptions.rate / sampleRate;
    this.start = options.processorOptions.rate * 0.09; // collected before it plays, for a connection that stutters
    this.most = options.processorOptions.rate * 0.6;
    this.queue = [];
    this.left = this.at = this.last = this.next = 0;
    this.playing = this.over = false;
    this.port.onmessage = ({ data }) => {
      if (!data) { this.over = true; return; }
      this.queue.push(data);
      this.left += data.length;
      while (this.left > this.most) { this.left -= this.queue.shift().length - this.at; this.at = 0; } // too late to hear
    };
  }

  take() {
    if (!this.queue.length) return 0;
    const value = this.queue[0][this.at++];
    this.left--;
    if (this.at >= this.queue[0].length) { this.queue.shift(); this.at = 0; }
    return value;
  }

  process(_inputs, [output]) {
    if (this.over) return false;
    if (!this.playing && this.left >= this.start) this.playing = true;
    if (!this.playing) return true;
    for (let i = 0; i < 128; i++) {
      this.phase = (this.phase || 0) + this.step;
      while (this.phase >= 1) { this.phase -= 1; this.last = this.next; this.next = this.take(); }
      const value = this.last + (this.next - this.last) * this.phase;
      for (const side of output) side[i] = value;
    }
    if (!this.left) this.playing = false;
    return true;
  }
}
registerProcessor("microphone", Microphone);
registerProcessor("speaker", Speaker);
