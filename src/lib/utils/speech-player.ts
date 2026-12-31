/** Enough to ride out an uneven connection without a noticeable wait. */
const LEAD_SECONDS = 0.25;
const PCM_RATE = 24000;

/** Reads the rate out of a type such as `audio/pcm;rate=24000`. */
export const getPcmRate = (contentType: string | null) =>
	Number(contentType?.match(/rate=(\d+)/)?.[1]) || PCM_RATE;

/** Turns 16-bit samples that arrive in arbitrary pieces into audio. */
export const createPcmDecoder = () => {
	let rest = new Uint8Array(0);
	return (chunk: Uint8Array) => {
		const bytes = new Uint8Array(rest.length + chunk.length);
		bytes.set(rest);
		bytes.set(chunk, rest.length);
		const count = Math.floor(bytes.length / 2);
		rest = bytes.slice(count * 2);
		const view = new DataView(bytes.buffer);
		return Float32Array.from({ length: count }, (_, i) => view.getInt16(i * 2, true) / 32768);
	};
};

const untilAborted = (signal: AbortSignal, seconds: number) =>
	new Promise<void>((resolve) => {
		const finish = () => {
			clearTimeout(timer);
			signal.removeEventListener('abort', finish);
			resolve();
		};
		const timer = setTimeout(finish, seconds * 1000);
		signal.addEventListener('abort', finish, { once: true });
		if (signal.aborted) finish();
	});

/** Plays speech while it is still arriving, each sentence right after the one before. */
export class SpeechPlayer {
	#context = new AudioContext({ sampleRate: PCM_RATE });
	#analyser = this.#context.createAnalyser();
	#samples = new Float32Array((this.#analyser.fftSize = 512));
	#output = this.#connectOutput();
	/** When the audio received so far will have been played. */
	#end = 0;

	#connectOutput() {
		const output = this.#context.createGain();
		output.connect(this.#analyser);
		this.#analyser.connect(this.#context.destination);
		return output;
	}

	get level() {
		this.#analyser.getFloatTimeDomainData(this.#samples);
		return Math.sqrt(
			this.#samples.reduce((sum, value) => sum + value * value, 0) / this.#samples.length
		);
	}

	/** Whether the browser allows sound now. It does not before the person has used the page. */
	async start() {
		await Promise.race([
			this.#context.resume(),
			new Promise((resolve) => setTimeout(resolve, 500))
		]);
		return this.#context.state === 'running';
	}

	/** Resolves once all of it has arrived, which is before all of it was heard. */
	async play(
		body: ReadableStream<Uint8Array>,
		rate: number,
		signal: AbortSignal,
		onStart: () => void
	) {
		await this.#context.resume();
		const output = this.#output;
		const decode = createPcmDecoder();
		const reader = body.getReader();
		let waiting: Float32Array[] = [];
		let started = false;

		const schedule = () => {
			const length = waiting.reduce((sum, samples) => sum + samples.length, 0);
			if (!length || signal.aborted) return;
			const buffer = this.#context.createBuffer(1, length, rate);
			let offset = 0;
			for (const samples of waiting) {
				buffer.copyToChannel(samples as Float32Array<ArrayBuffer>, 0, offset);
				offset += samples.length;
			}
			waiting = [];
			const source = this.#context.createBufferSource();
			source.buffer = buffer;
			source.connect(output);
			const start = Math.max(this.#end, this.#context.currentTime + 0.02);
			source.start(start);
			this.#end = start + buffer.duration;
			if (!started) {
				started = true;
				void untilAborted(signal, start - this.#context.currentTime).then(() => {
					if (!signal.aborted) onStart();
				});
			}
		};

		const cancel = () => void reader.cancel().catch(() => {});
		signal.addEventListener('abort', cancel, { once: true });
		try {
			while (!signal.aborted) {
				const { done, value } = await reader.read();
				if (value) waiting.push(decode(value));
				const seconds = waiting.reduce((sum, samples) => sum + samples.length, 0) / rate;
				const running = this.#end > this.#context.currentTime;
				if (done || running || seconds >= LEAD_SECONDS) schedule();
				if (done) break;
			}
		} finally {
			signal.removeEventListener('abort', cancel);
		}
	}

	/** Resolves when everything received so far was heard, or all but the last few seconds of it. */
	async finished(signal: AbortSignal, secondsLeft = 0) {
		await untilAborted(signal, this.#end - this.#context.currentTime - secondsLeft);
	}

	stop() {
		const now = this.#context.currentTime;
		// Cutting a wave short is audible as a click.
		this.#output.gain.setTargetAtTime(0, now, 0.015);
		const silenced = this.#output;
		setTimeout(() => silenced.disconnect(), 100);
		this.#output = this.#connectOutput();
		this.#end = 0;
	}

	close() {
		this.stop();
		setTimeout(() => void this.#context.close(), 100);
	}
}
