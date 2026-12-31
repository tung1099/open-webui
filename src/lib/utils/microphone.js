/* global globalThis */
/* Hands the microphone over in stretches of 20 ms, also while the page is in the background. */
class Microphone extends AudioWorkletProcessor {
	constructor() {
		super();
		const { sampleRate } = /** @type {any} */ (globalThis);
		this.frame = new Float32Array(Math.round(sampleRate / 50));
		this.length = 0;
	}

	/** @param {Float32Array[][]} inputs */
	process(inputs) {
		for (const sample of inputs[0]?.[0] ?? []) {
			this.frame[this.length++] = sample;
			if (this.length === this.frame.length) {
				this.port.postMessage(this.frame.slice());
				this.length = 0;
			}
		}
		return true;
	}
}
registerProcessor('microphone', Microphone);
