import { describe, expect, it } from 'vitest';
import { VoiceActivity, type VoiceEvent } from './voice-activity';

const level = (decibels: number) => 10 ** (decibels / 20);

/** Speech at 5 syllables per second: loud for 140 ms, then a dip of 60 ms. */
const speech = (ms: number, loud = -22, dip = -45) =>
	Array.from({ length: ms / 20 }, (_, i) => (i % 10 < 7 ? loud : dip));
const steady = (ms: number, decibels: number) => Array(ms / 20).fill(decibels);

const listen = (activity: VoiceActivity, decibels: number[], guarded = false) => {
	const events: [VoiceEvent, number][] = [];
	decibels.forEach((value, i) => {
		const event = activity.update(level(value), 20, guarded);
		if (event) events.push([event, (i + 1) * 20]);
	});
	return events;
};

describe('VoiceActivity', () => {
	it('hears speech and ends it after a pause', () => {
		const events = listen(new VoiceActivity(), [
			...steady(1000, -65),
			...speech(2000),
			...steady(1500, -65)
		]);
		expect(events.map(([event]) => event)).toEqual(['start', 'end']);
		expect(events[0][1]).toBeLessThanOrEqual(1200);
		expect(events[1][1]).toBeLessThanOrEqual(4000);
	});

	it('keeps going through a short pause between words', () => {
		const events = listen(new VoiceActivity(), [
			...steady(1000, -65),
			...speech(1000),
			...steady(700, -65),
			...speech(1000),
			...steady(1500, -65)
		]);
		expect(events.map(([event]) => event)).toEqual(['start', 'end']);
	});

	it('ignores a loud but steady room, and still hears speech in it', () => {
		const activity = new VoiceActivity();
		expect(listen(activity, steady(3000, -38))).toEqual([]);
		const events = listen(activity, [...speech(2000, -15, -38), ...steady(1500, -38)]);
		expect(events.map(([event]) => event)).toEqual(['start', 'end']);
	});

	it('does not take the room for speech when the microphone starts with zeros', () => {
		const activity = new VoiceActivity();
		activity.update(0, 20);
		activity.update(0, 20);
		expect(listen(activity, steady(3000, -46))).toEqual([]);
	});

	it('does not wait forever for a noise that never stops', () => {
		const events = listen(new VoiceActivity(), [...steady(2000, -65), ...steady(8000, -35)]);
		expect(events.map(([event]) => event)).toEqual(['start', 'end']);
	});

	it('does not take a click for speech', () => {
		const events = listen(new VoiceActivity(), [
			...steady(1000, -65),
			...steady(60, -10),
			...steady(1500, -65)
		]);
		expect(events).toEqual([]);
	});

	it('takes more to interrupt a reply', () => {
		const cough = [...steady(1000, -65), ...steady(200, -20), ...steady(1500, -65)];
		expect(listen(new VoiceActivity(), cough, true)).toEqual([]);
		expect(listen(new VoiceActivity(), cough).length).toBeGreaterThan(0);
		const sentence = [...steady(1000, -65), ...speech(1500), ...steady(1500, -65)];
		expect(listen(new VoiceActivity(), sentence, true)[0][0]).toBe('start');
	});
});
