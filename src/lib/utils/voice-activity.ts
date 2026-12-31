export type VoiceEvent = 'start' | 'end' | 'discard' | null;

/** Below this nothing counts as speech, however quiet the room is. */
const QUIETEST_SPEECH_DB = -48;
const LOUDEST_THRESHOLD_DB = -20;
const SILENCE_DB = -70;
/** How far speech stands out from the room. */
const MARGIN_DB = 10;
/** Speech fades at the end of a word, so staying in it takes less than starting it. */
const HYSTERESIS_DB = 4;
/** Extra margin while the assistant is busy, when a false start costs its reply. */
const GUARD_DB = 6;

const START_MS = 100;
const GUARDED_START_MS = 300;
const END_MS = 900;
const SHORTEST_SPEECH_MS = 200;

const FLOOR_BUCKET_MS = 250;
const FLOOR_BUCKETS = 16;

export const toDecibels = (level: number) =>
	level > 0 ? Math.max(SILENCE_DB, 20 * Math.log10(level)) : SILENCE_DB;

/**
 * Tells speech from the noise of the room by its loudness.
 *
 * The room is the quietest moment of the last few seconds: speech dips between syllables, a fan
 * does not. So a noise that keeps going stops counting as speech on its own.
 */
export class VoiceActivity {
	speaking = false;

	#buckets: number[] = [];
	#bucketMs = 0;
	#smoothed: number | null = null;
	#voicedMs = 0;
	#totalVoicedMs = 0;
	#silentMs = 0;

	/** Takes the loudness of the next stretch of audio as a root mean square between 0 and 1. */
	update(level: number, ms: number, guarded = false): VoiceEvent {
		// A microphone that has only just opened sends zeros, which say nothing about the room.
		if (!level && !this.#buckets.length) return null;
		const decibels = toDecibels(level);
		const threshold =
			Math.min(
				LOUDEST_THRESHOLD_DB,
				Math.max(QUIETEST_SPEECH_DB, this.#trackRoom(decibels, ms) + MARGIN_DB)
			) + (guarded ? GUARD_DB : 0);

		if (!this.speaking) {
			this.#voicedMs =
				decibels > threshold ? this.#voicedMs + ms : Math.max(0, this.#voicedMs - ms / 2);
			if (this.#voicedMs < (guarded ? GUARDED_START_MS : START_MS)) return null;
			this.speaking = true;
			this.#totalVoicedMs = this.#voicedMs;
			this.#silentMs = 0;
			return 'start';
		}

		if (decibels > threshold - HYSTERESIS_DB) {
			this.#totalVoicedMs += ms;
			this.#silentMs = 0;
			return null;
		}
		this.#silentMs += ms;
		if (this.#silentMs < END_MS) return null;
		const event = this.#totalVoicedMs < SHORTEST_SPEECH_MS ? 'discard' : 'end';
		this.reset();
		return event;
	}

	/** Forgets the current speech, but not the room. */
	reset() {
		this.speaking = false;
		this.#voicedMs = this.#totalVoicedMs = this.#silentMs = 0;
	}

	#trackRoom(decibels: number, ms: number) {
		this.#smoothed =
			this.#smoothed === null
				? decibels
				: this.#smoothed + (decibels - this.#smoothed) * Math.min(1, ms / 100);
		this.#bucketMs += ms;
		if (!this.#buckets.length || this.#bucketMs > FLOOR_BUCKET_MS) {
			this.#buckets.push(this.#smoothed);
			if (this.#buckets.length > FLOOR_BUCKETS) this.#buckets.shift();
			this.#bucketMs = 0;
		}
		const last = this.#buckets.length - 1;
		this.#buckets[last] = Math.min(this.#buckets[last], this.#smoothed);
		return Math.min(...this.#buckets);
	}
}
