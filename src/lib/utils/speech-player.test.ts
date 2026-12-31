import { describe, expect, it } from 'vitest';
import { createPcmDecoder, getPcmRate } from './speech-player';
import { encodeWav } from './voice-recorder';

describe('speech audio', () => {
	it('reads samples that are split between two pieces', () => {
		const bytes = new Uint8Array(new Int16Array([16384, -16384, 32767]).buffer);
		const decode = createPcmDecoder();
		const samples = [bytes.slice(0, 1), bytes.slice(1, 5), bytes.slice(5)].flatMap((piece) => [
			...decode(piece)
		]);
		expect(samples).toHaveLength(3);
		expect(samples[0]).toBeCloseTo(0.5);
		expect(samples[1]).toBeCloseTo(-0.5);
		expect(samples[2]).toBeCloseTo(1, 3);
	});

	it('finds the sample rate in the content type', () => {
		expect(getPcmRate('audio/pcm;rate=16000')).toBe(16000);
		expect(getPcmRate('audio/pcm')).toBe(24000);
		expect(getPcmRate(null)).toBe(24000);
	});

	it('writes recordings as 16-bit mono WAV', async () => {
		const wav = encodeWav(new Float32Array([0, 1, -1]), 16000);
		const view = new DataView(await wav.arrayBuffer());
		expect(view.byteLength).toBe(50);
		expect(view.getUint32(24, true)).toBe(16000);
		expect(view.getInt16(46, true)).toBe(32767);
	});
});
