import { VoiceActivity } from './voice-activity';

/** The rate speech recognition works at. */
const WAV_RATE = 16000;
/** Speech is noticed a moment after it began, so this much of the time before is kept. */
const LEAD_IN_MS = 500;
/** A soft first word does not count yet while the assistant is busy. */
const GUARDED_LEAD_IN_MS = 1200;
const LONGEST_SPEECH_MS = 60_000;

export const encodeWav = (samples: Float32Array, rate: number) => {
	const view = new DataView(new ArrayBuffer(44 + samples.length * 2));
	const text = (offset: number, value: string) => {
		for (let i = 0; i < value.length; i++) view.setUint8(offset + i, value.charCodeAt(i));
	};
	text(0, 'RIFF');
	view.setUint32(4, 36 + samples.length * 2, true);
	text(8, 'WAVEfmt ');
	view.setUint32(16, 16, true);
	view.setUint16(20, 1, true);
	view.setUint16(22, 1, true);
	view.setUint32(24, rate, true);
	view.setUint32(28, rate * 2, true);
	view.setUint16(32, 2, true);
	view.setUint16(34, 16, true);
	text(36, 'data');
	view.setUint32(40, samples.length * 2, true);
	samples.forEach((sample, i) =>
		view.setInt16(44 + i * 2, Math.max(-1, Math.min(1, sample)) * 32767, true)
	);
	return new Blob([view.buffer], { type: 'audio/wav' });
};

const toWav = async (frames: Float32Array[], rate: number) => {
	const length = frames.reduce((sum, frame) => sum + frame.length, 0);
	const context = new OfflineAudioContext(1, Math.ceil((length * WAV_RATE) / rate), WAV_RATE);
	const buffer = context.createBuffer(1, length, rate);
	let offset = 0;
	for (const frame of frames) {
		buffer.copyToChannel(frame as Float32Array<ArrayBuffer>, 0, offset);
		offset += frame.length;
	}
	const source = context.createBufferSource();
	source.buffer = buffer;
	source.connect(context.destination);
	source.start();
	return encodeWav((await context.startRendering()).getChannelData(0), WAV_RATE);
};

type Handlers = {
	onLevel: (level: number) => void;
	onStart: () => void;
	onSpeech: (recording: Promise<Blob>) => void;
	/** What sounded like speech was too short to be any. */
	onDiscard: () => void;
	onLost: () => void;
};

/** Listens to the microphone and hands over each thing that is said. */
export class VoiceRecorder {
	/** `guarded` takes more to be convinced that someone speaks, `closed` hears nothing. */
	#gate: 'open' | 'guarded' | 'closed' = 'open';
	#activity = new VoiceActivity();
	#frames: Float32Array[] = [];
	#context?: AudioContext;
	#stream?: MediaStream;
	#stopped = false;

	constructor(private handlers: Handlers) {}

	get speaking() {
		return this.#activity.speaking;
	}

	setGate(gate: 'open' | 'guarded' | 'closed') {
		if (gate === 'closed' && this.#gate !== 'closed') this.discard();
		this.#gate = gate;
	}

	async start() {
		const stream = await navigator.mediaDevices.getUserMedia({
			audio: {
				channelCount: 1,
				echoCancellation: true,
				noiseSuppression: true,
				autoGainControl: true
			}
		});
		if (this.#stopped) {
			stream.getTracks().forEach((track) => track.stop());
			return;
		}
		this.#stream = stream;
		const context = (this.#context = new AudioContext());
		await context.audioWorklet.addModule(new URL('./microphone.js', import.meta.url));
		if (this.#stopped) return;
		const microphone = new AudioWorkletNode(context, 'microphone');
		microphone.port.onmessage = ({ data }) => this.#hear(data);
		context.createMediaStreamSource(stream).connect(microphone);
		// Silent, but a node that leads nowhere may not run.
		microphone.connect(context.destination);
		stream.getAudioTracks()[0].onended = () => this.handlers.onLost();
		await context.resume();
	}

	stop() {
		this.#stopped = true;
		this.#stream?.getTracks().forEach((track) => track.stop());
		void this.#context?.close();
		this.#stream = this.#context = undefined;
		this.#frames = [];
	}

	/** Drops what is being said. */
	discard() {
		this.#frames = [];
		const wasSpeaking = this.#activity.speaking;
		this.#activity.reset();
		this.handlers.onLevel(0);
		if (wasSpeaking) this.handlers.onDiscard();
	}

	#hear(frame: Float32Array) {
		if (this.#stopped || this.#gate === 'closed') return;
		const rate = this.#context!.sampleRate;
		const ms = (frame.length / rate) * 1000;
		const level = Math.sqrt(frame.reduce((sum, value) => sum + value * value, 0) / frame.length);
		this.handlers.onLevel(level);

		const guarded = this.#gate === 'guarded';
		this.#frames.push(frame);
		const event = this.#activity.update(level, ms, guarded);
		if (event === 'start') {
			this.handlers.onStart();
		} else if (event === 'discard') {
			this.#frames = [];
			this.handlers.onDiscard();
		} else if (event === 'end' || this.#frames.length * ms > LONGEST_SPEECH_MS) {
			const frames = this.#frames;
			this.#frames = [];
			this.#activity.reset();
			this.handlers.onSpeech(toWav(frames, rate));
		} else if (!this.#activity.speaking) {
			const kept = Math.ceil((guarded ? GUARDED_LEAD_IN_MS : LEAD_IN_MS) / ms);
			if (this.#frames.length > kept) this.#frames = this.#frames.slice(-kept);
		}
	}
}
