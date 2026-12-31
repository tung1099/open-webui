<script lang="ts">
	import { getAccessToken } from '$lib/stores/session';
	import { config, settings, voiceCall, TTSWorker } from '$lib/stores';
	import { onMount, tick, getContext, createEventDispatcher } from 'svelte';

	const dispatch = createEventDispatcher();

	import { blobToFile } from '$lib/utils';
	import { generateEmoji } from '$lib/apis';
	import { streamSpeech, synthesizeOpenAISpeech, transcribeAudio } from '$lib/apis/audio';
	import { updateUserSettings } from '$lib/apis/users';
	import { SpeechPlayer } from '$lib/utils/speech-player';
	import { VoiceRecorder } from '$lib/utils/voice-recorder';

	import { toast } from 'svelte-sonner';

	import Spinner from '$lib/components/common/Spinner.svelte';
	import Camera from '$lib/components/icons/Camera.svelte';
	import Mic from '$lib/components/icons/Mic.svelte';
	import Stop from '$lib/components/icons/Stop.svelte';
	import XMark from '$lib/components/icons/XMark.svelte';
	import CallButton from './CallOverlay/CallButton.svelte';
	import VideoInputMenu from './CallOverlay/VideoInputMenu.svelte';
	import VoiceMenu from './CallOverlay/VoiceMenu.svelte';
	import VoiceOrb from './CallOverlay/VoiceOrb.svelte';
	import { KokoroWorker } from '$lib/workers/KokoroWorker';
	import VoiceAvatar from './CallOverlay/VoiceAvatar.svelte';
	import type { AvatarAnimationCommand } from '$lib/utils/voice-avatar';
	import { getChatContext } from '$lib/components/chat/context';

	const { models, audioQueue } = getChatContext();

	const i18n: any = getContext('i18n');

	export let eventTarget: EventTarget;
	export let submitPrompt: Function;
	export let stopResponse: Function;
	export let files: any[];
	export let chatId: string;
	export let modelId: string;
	export let chatStreaming = false;

	$: model = ($models ?? []).find((m) => m.id === modelId);

	let destroyed = false;

	// ── Listening ───────────────────────────────────────────────────────────

	let microphone: 'connecting' | 'ready' | 'blocked' | 'insecure' | 'unavailable' = 'connecting';
	let recorder: VoiceRecorder | undefined;
	let muted = false;
	let hearing = false;
	let inputLevel = 0;
	let transcribing = 0;
	let sending = false;
	/** What was understood but not sent yet, because the person went on talking. */
	let transcripts: string[] = [];
	let transcription = Promise.resolve();

	$: canInterrupt = $settings?.voiceInterruption ?? false;
	$: if (recorder) {
		recorder.setGate(
			muted || previewing || (speaking && !canInterrupt)
				? 'closed'
				: assistantBusy || sending
					? 'guarded'
					: 'open'
		);
	}

	const listen = async () => {
		recorder?.stop();
		microphone = 'connecting';
		if (!navigator.mediaDevices) {
			microphone = window.isSecureContext ? 'unavailable' : 'insecure';
			return;
		}
		const current = new VoiceRecorder({
			onLevel: (level) => (inputLevel = level),
			onStart: () => {
				hearing = true;
				if (assistantBusy) interrupt();
			},
			onSpeech: (recording) => {
				hearing = false;
				transcribe(recording);
			},
			onDiscard: () => {
				hearing = false;
				void send();
			},
			onLost: () => (microphone = 'unavailable')
		});
		recorder = current;
		try {
			await current.start();
			microphone = 'ready';
		} catch (error) {
			console.error('Could not open the microphone:', error);
			current.stop();
			microphone = (error as Error).name === 'NotAllowedError' ? 'blocked' : 'unavailable';
		}
	};

	const transcribe = (recording: Promise<Blob>) => {
		transcribing += 1;
		transcription = transcription.then(async () => {
			try {
				const result = await transcribeAudio(
					getAccessToken(),
					blobToFile(await recording, 'recording.wav'),
					$settings?.audio?.stt?.language
				);
				if (result?.text?.trim()) transcripts.push(result.text.trim());
			} catch (error) {
				if (!destroyed) toast.error(`${error}`);
			}
			transcribing -= 1;
			void send();
		});
	};

	const send = async () => {
		if (destroyed || !transcripts.length || transcribing || recorder?.speaking) return;
		const prompt = transcripts.join(' ');
		transcripts = [];
		heard = prompt;
		spoken = [];
		sending = true;
		try {
			if (cameraStream) files = [{ type: 'image', url: takeScreenshot() }];
			const result = await submitPrompt(prompt, { _raw: true });
			if (result?.status === 'rejected' || result?.status === 'deferred')
				toast.error($i18n.t('Your message was not sent. Please try again.'));
		} catch (error) {
			toast.error(`${error}`);
		}
		sending = false;
		void releaseIfReplyFailed();
	};

	// Muting lasts until the person ends it. Opening the microphone for them would be a surprise.
	const toggleMute = () => (muted = !muted);

	// ── Speaking ────────────────────────────────────────────────────────────

	let currentMessageId = '';
	/** From the moment a reply is asked for until its last word was heard. */
	let assistantBusy = false;
	/** Whether sound comes out right now. */
	let speaking = false;
	let interrupted = false;
	let previewing = false;
	let replyComplete = false;
	let outputLevel = 0;

	/** Sentences of the reply that are still to be spoken. */
	let sentences: string[] = [];
	let wakeUp = () => {};

	let heard = '';
	let spoken: string[] = [];
	let emoji: string | null = null;

	let speech = new AbortController();
	let player: SpeechPlayer | undefined;
	let callAudioElement: HTMLAudioElement;
	let currentUtterance: SpeechSynthesisUtterance | null = null;
	const recordings = new Map<string, Promise<string | null>>();
	const emojis = new Map<string, string>();
	/** Set once the engine turned out not to stream. */
	let streamingRefused = false;
	let failureShown = false;

	$: playbackRate = $settings?.audio?.tts?.playbackRate ?? 1;
	$: usesKokoro = $settings?.audio?.tts?.engine === 'browser-kokoro';
	$: usesBrowserVoice = !usesKokoro && !$config?.audio?.tts?.engine;
	// Only a media element changes the speed without changing the pitch.
	$: canStream =
		!streamingRefused &&
		!usesKokoro &&
		$config?.audio?.tts?.engine === 'openai' &&
		playbackRate === 1;

	// Get voice: model-specific > user settings > config default
	$: voice =
		model?.info?.meta?.tts?.voice ||
		($settings?.audio?.tts?.defaultVoice === $config?.audio?.tts?.voice
			? ($settings?.audio?.tts?.voice ?? $config?.audio?.tts?.voice)
			: $config?.audio?.tts?.voice) ||
		'';

	const showFailure = (error: unknown) => {
		console.error('Could not speak:', error);
		if (failureShown || destroyed) return;
		failureShown = true;
		toast.error(`${error}`);
	};

	const prepareEmoji = async (text: string) => {
		if (!($settings?.showEmojiInCall ?? false)) return;
		const result = await generateEmoji(getAccessToken(), modelId, text, chatId).catch(() => null);
		if (result) emojis.set(text, result);
	};

	const showSentence = (text: string) => {
		speaking = true;
		spoken = [...spoken, text];
		emoji = emojis.get(text) ?? null;
	};

	/** The URL of the whole sentence as audio, for engines that cannot stream it. */
	const synthesize = (text: string) => {
		let recording = recordings.get(text);
		if (!recording) {
			recording = (async () => {
				if (usesKokoro) return (await $TTSWorker?.generate({ text, voice })) ?? null;
				const res = await synthesizeOpenAISpeech(getAccessToken(), voice, text);
				return res ? URL.createObjectURL(await res.blob()) : null;
			})().catch((error) => {
				showFailure(error);
				return null;
			});
			recordings.set(text, recording);
		}
		return recording;
	};

	const forgetRecordings = () => {
		for (const recording of recordings.values())
			void recording.then((url) => url && URL.revokeObjectURL(url));
		recordings.clear();
	};

	const say = async (text: string, signal: AbortSignal) => {
		if (canStream) {
			try {
				const reply = await streamSpeech(getAccessToken(), voice, text, signal);
				if (reply) {
					player ??= new SpeechPlayer();
					await player.play(reply.body, reply.rate, signal, () => {
						showSentence(text);
						if (!playbackFrame) measurePlayer();
					});
					return;
				}
				streamingRefused = true;
			} catch (error) {
				if (signal.aborted) return;
				console.error('Could not stream speech:', error);
			}
		}
		await player?.finished(signal);
		if (signal.aborted) return;
		if (usesBrowserVoice) return speakWithBrowser(text, signal);
		const url = await synthesize(text);
		if (signal.aborted) return;
		if (url) await playAudio(url, text, signal);
		else spoken = [...spoken, text];
	};

	const speakReply = async (signal: AbortSignal) => {
		while (!signal.aborted) {
			const text = sentences.shift();
			if (text !== undefined) {
				await say(text, signal);
				continue;
			}
			if (replyComplete) break;
			let waiting = true;
			// The model may pause to use a tool. Nothing is being said meanwhile.
			void player?.finished(signal).then(() => {
				if (waiting) stopMeasuring();
			});
			await new Promise<void>((resolve) => {
				wakeUp = resolve;
				signal.addEventListener('abort', () => resolve(), { once: true });
			});
			waiting = false;
		}
		await player?.finished(signal);
		if (signal.aborted) return;
		stopMeasuring();
		assistantBusy = false;
	};

	const speakWithBrowser = (text: string, signal: AbortSignal) =>
		new Promise<void>((resolve) => {
			let attempts = 0;
			const finish = () => {
				clearInterval(waitForVoices);
				signal.removeEventListener('abort', finish);
				currentUtterance = null;
				stopMeasuring();
				resolve();
			};
			const waitForVoices = setInterval(() => {
				const voices = speechSynthesis.getVoices();
				if (!voices.length) {
					// Some browsers never have any, and would leave the call waiting.
					if (++attempts < 20) return;
					showFailure($i18n.t('This browser has no voice to read replies aloud.'));
					spoken = [...spoken, text];
					return finish();
				}
				clearInterval(waitForVoices);
				const utterance = new SpeechSynthesisUtterance(text);
				currentUtterance = utterance;
				utterance.rate = playbackRate;
				utterance.voice = voices.find(({ voiceURI }) => voiceURI === voice) ?? null;
				utterance.onstart = () => {
					if (!signal.aborted) showSentence(text);
				};
				utterance.onend = utterance.onerror = finish;
				speechSynthesis.speak(utterance);
			}, 100);
			signal.addEventListener('abort', finish, { once: true });
			if (signal.aborted) finish();
		});

	const playAudio = (url: string, text: string, signal: AbortSignal) =>
		new Promise<void>((resolve) => {
			const audio = callAudioElement;
			if (!audio) return resolve();
			let shown = false;
			const finish = () => {
				audio.onplaying = audio.onwaiting = audio.onended = audio.onerror = audio.onpause = null;
				signal.removeEventListener('abort', finish);
				stopMeasuring();
				resolve();
			};
			audio.src = url;
			// interrupt mutes it; unmuting after play() outside a gesture makes WebKit pause it
			audio.muted = false;
			audio.playbackRate = playbackRate;
			audio.onplaying = () => {
				if (!shown) showSentence(text);
				shown = speaking = true;
				void measureElement(audio);
			};
			audio.onwaiting = stopMeasuring;
			audio.onended = audio.onerror = audio.onpause = finish;
			signal.addEventListener('abort', finish, { once: true });
			audio.play().catch((error) => {
				if (!signal.aborted) console.error(error);
				finish();
			});
		});

	/** Silences the reply and, unless a new one takes its place, stops writing it too. */
	const interrupt = (stopChat = true) => {
		speech.abort();
		sentences = [];
		interrupted = true;
		stopMeasuring();
		player?.stop();
		avatarView?.cancelAnimation();
		if (currentUtterance) speechSynthesis.cancel();
		if (callAudioElement) {
			callAudioElement.muted = true;
			callAudioElement.pause();
		}
		if (stopChat && (chatStreaming || (assistantBusy && !replyComplete))) stopResponse();
		assistantBusy = previewing = false;
		emoji = null;
	};

	const changeVoice = async (id: string) => {
		const tts = {
			...$settings?.audio?.tts,
			voice: id,
			defaultVoice: $config?.audio?.tts?.voice ?? ''
		};
		const audio = { ...$settings?.audio, tts };
		settings.set({ ...$settings, audio });
		await tick();
		forgetRecordings();
		failureShown = false;
		void updateUserSettings(getAccessToken(), { ui: { audio } }).catch((error) =>
			toast.error(`${error}`)
		);
		if (assistantBusy) return;

		interrupt(false);
		speech = new AbortController();
		const { signal } = speech;
		const before = spoken;
		previewing = true;
		await say($i18n.t('Hello, this is how I sound.'), signal);
		await player?.finished(signal);
		if (signal.aborted) return;
		stopMeasuring();
		previewing = false;
		spoken = before;
	};

	const changeInterruption = (voiceInterruption: boolean) => {
		settings.set({ ...$settings, voiceInterruption });
		void updateUserSettings(getAccessToken(), { ui: { voiceInterruption } }).catch((error) =>
			toast.error(`${error}`)
		);
	};

	// ── The reply as it is written ──────────────────────────────────────────

	const chatStartHandler = (event: Event) => {
		const { id } = (event as CustomEvent).detail;
		if (currentMessageId === id) return;
		interrupt(false);
		currentMessageId = id;
		interrupted = replyComplete = failureShown = false;
		spoken = [];
		assistantBusy = true;
		speech = new AbortController();
		void speakReply(speech.signal);
	};

	const chatEventHandler = (event: Event) => {
		const { id, content } = (event as CustomEvent).detail;
		if (!currentMessageId) chatStartHandler(event);
		if (currentMessageId !== id || interrupted) return;
		sentences.push(content);
		if (!assistantBusy) {
			// It was given up on, but was only slow.
			assistantBusy = true;
			replyComplete = false;
			void speakReply(speech.signal);
		}
		if (!canStream && !usesBrowserVoice) void synthesize(content);
		void prepareEmoji(content);
		wakeUp();
	};

	const completeReply = () => {
		replyComplete = true;
		// The call began during this reply and none of it was left to speak.
		if (!currentMessageId) assistantBusy = false;
		wakeUp();
	};

	const chatFinishHandler = (event: Event) => {
		const { id } = (event as CustomEvent).detail;
		if (!currentMessageId || currentMessageId === id) completeReply();
	};

	/** A reply that fails never announces its end, and the call would wait for it for good. */
	const releaseIfReplyFailed = async () => {
		const id = currentMessageId;
		await new Promise((resolve) => setTimeout(resolve, 1000));
		if (!destroyed && !chatStreaming && !sending && !replyComplete && currentMessageId === id)
			completeReply();
	};
	$: if (!chatStreaming && assistantBusy) void releaseIfReplyFailed();

	// ── Loudness of the voice, which moves the orb and the avatar's mouth ───

	let playbackContext: AudioContext | undefined;
	let playbackSource: MediaElementAudioSourceNode | undefined;
	let playbackAnalyser: AnalyserNode | undefined;
	let playbackFrame = 0;

	const stopMeasuring = () => {
		cancelAnimationFrame(playbackFrame);
		playbackFrame = 0;
		speaking = false;
		outputLevel = 0;
	};

	const measurePlayer = () => {
		if (destroyed || !player) return;
		outputLevel = player.level;
		playbackFrame = requestAnimationFrame(measurePlayer);
	};

	const measureElement = async (audio: HTMLAudioElement) => {
		if (!showAvatar) return;
		try {
			if (!playbackContext) {
				playbackContext = new AudioContext();
				playbackAnalyser = playbackContext.createAnalyser();
				playbackAnalyser.fftSize = 256;
			}
			await playbackContext.resume();
			if (destroyed || audio.paused || audio.ended || playbackContext.state !== 'running') return;
			if (!playbackSource) {
				playbackSource = playbackContext.createMediaElementSource(audio);
				playbackSource.connect(playbackAnalyser!);
				playbackAnalyser!.connect(playbackContext.destination);
			}
			cancelAnimationFrame(playbackFrame);
			const samples = new Float32Array(playbackAnalyser!.fftSize);
			const sample = () => {
				if (destroyed || audio.paused || audio.ended) return;
				playbackAnalyser!.getFloatTimeDomainData(samples);
				outputLevel = Math.sqrt(
					samples.reduce((sum, value) => sum + value * value, 0) / samples.length
				);
				playbackFrame = requestAnimationFrame(sample);
			};
			sample();
		} catch (error) {
			console.error('Could not analyse avatar playback:', error);
			outputLevel = 0;
		}
	};

	// ── Avatar ──────────────────────────────────────────────────────────────

	let avatarView: VoiceAvatar | undefined;
	let failedAvatar = '';
	let readyAvatar = '';
	$: avatar = model?.info?.meta?.voice_avatar;
	$: showAvatar = !!avatar?.file_id && failedAvatar !== avatar.file_id;
	$: if (camera) {
		avatarView?.cancelAnimation();
		readyAvatar = '';
	}

	const cancelAvatarAnimation = () => {
		interrupted = true;
		avatarView?.cancelAnimation();
	};
	const playAvatarAnimation = (event: Event) => {
		const command = (event as CustomEvent<AvatarAnimationCommand>).detail;
		if (interrupted || command.messageId !== currentMessageId) {
			command.result = { status: 'cancelled' };
		} else if (
			!destroyed &&
			$voiceCall &&
			showAvatar &&
			!camera &&
			readyAvatar === avatar?.file_id
		) {
			command.result = { status: avatarView?.playAnimation(command.name) ?? 'unavailable' };
		}
	};

	// ── Camera ──────────────────────────────────────────────────────────────

	let camera = false;
	let cameraStream: MediaStream | null = null;
	let videoElement: HTMLVideoElement;
	let videoInputDevices: { deviceId: string; label: string }[] = [];
	let selectedVideoInputDeviceId = localStorage.getItem('selectedVideoInputDeviceId');

	const startVideoStream = async () => {
		try {
			const stream =
				selectedVideoInputDeviceId === 'screen'
					? await navigator.mediaDevices.getDisplayMedia({ video: true, audio: false })
					: await navigator.mediaDevices.getUserMedia({
							// The camera chosen last time may not be there any more.
							video: selectedVideoInputDeviceId
								? { deviceId: { ideal: selectedVideoInputDeviceId } }
								: true
						});
			if (destroyed || !camera) {
				stream.getTracks().forEach((track) => track.stop());
				return;
			}
			cameraStream = stream;
			videoElement.srcObject = stream;
			await videoElement.play();

			// Cameras have names only after the permission was given.
			const devices = await navigator.mediaDevices.enumerateDevices();
			videoInputDevices = devices.filter(({ kind }) => kind === 'videoinput');
			if ('getDisplayMedia' in navigator.mediaDevices)
				videoInputDevices = [
					...videoInputDevices,
					{ deviceId: 'screen', label: $i18n.t('Screen Share') }
				];
		} catch (error) {
			console.error('Error accessing webcam:', error);
			toast.error($i18n.t('The camera could not be opened.'));
			stopCamera();
		}
	};

	const stopVideoStream = () => {
		cameraStream?.getTracks().forEach((track) => track.stop());
		cameraStream = null;
	};

	const startCamera = async () => {
		camera = true;
		await tick();
		await startVideoStream();
	};

	const stopCamera = () => {
		stopVideoStream();
		camera = false;
	};

	const takeScreenshot = () => {
		const canvas = document.createElement('canvas');
		canvas.width = videoElement.videoWidth;
		canvas.height = videoElement.videoHeight;
		canvas.getContext('2d')?.drawImage(videoElement, 0, 0);
		return canvas.toDataURL('image/png');
	};

	// ── The call ────────────────────────────────────────────────────────────

	const endCall = () => {
		voiceCall.set(false);
		dispatch('close');
	};

	const handleKeydown = (e: KeyboardEvent) => {
		// Only handle M key when not typing in an input/textarea
		if (
			(e.key === 'm' || e.key === 'M') &&
			$settings?.keyboardShortcuts !== false &&
			!e.repeat &&
			!e.metaKey &&
			!e.ctrlKey &&
			!e.altKey
		) {
			const target = e.target as HTMLElement;
			if (
				target.tagName !== 'INPUT' &&
				target.tagName !== 'TEXTAREA' &&
				!target.isContentEditable
			) {
				e.preventDefault();
				toggleMute();
			}
		}
	};

	const loadKokoro = async () => {
		if (!usesKokoro || $TTSWorker) return;
		try {
			const worker = new KokoroWorker($settings.audio?.tts?.engineConfig?.dtype ?? 'fp32');
			TTSWorker.set(worker);
			await worker.init();
		} catch (error) {
			console.error(error);
			toast.error(`${error}`);
		}
	};

	onMount(() => {
		const listeners: [string, (event: Event) => void][] = [
			['chat:start', chatStartHandler],
			['chat', chatEventHandler],
			['chat:finish', chatFinishHandler],
			['voice:play_animation', playAvatarAnimation],
			['voice:cancel_animation', cancelAvatarAnimation]
		];
		for (const [name, listener] of listeners) eventTarget.addEventListener(name, listener);
		document.addEventListener('keydown', handleKeydown);

		// A message that is being read aloud would talk into the call.
		$audioQueue?.stop();
		// Mounted mid-reply, so chat:start was missed.
		if (chatStreaming) assistantBusy = true;
		void loadKokoro();
		void listen();

		return () => {
			destroyed = true;
			for (const [name, listener] of listeners) eventTarget.removeEventListener(name, listener);
			document.removeEventListener('keydown', handleKeydown);
			interrupt();
			recorder?.stop();
			stopVideoStream();
			forgetRecordings();
			player?.close();
			playbackSource?.disconnect();
			void playbackContext?.close();
		};
	});

	$: status =
		microphone === 'connecting'
			? $i18n.t('Connecting...')
			: speaking
				? $i18n.t('Speaking')
				: transcribing || sending || assistantBusy || previewing
					? $i18n.t('Thinking...')
					: microphone !== 'ready'
						? $i18n.t('Microphone off')
						: muted
							? $i18n.t('Microphone off')
							: $i18n.t('Listening');
	$: microphoneProblem = {
		blocked: $i18n.t('Allow the microphone for this site in your browser, then try again.'),
		insecure: $i18n.t('Voice calls need a secure connection (HTTPS).'),
		unavailable: $i18n.t('No microphone could be used. Connect one, then try again.')
	}[microphone as string];
	$: captions = spoken.slice(-3);
</script>

{#if $voiceCall}
	<!-- A media element can only have one Web Audio source, even after its context closes. -->
	<audio bind:this={callAudioElement} class="hidden"></audio>
	<section
		class="flex h-full max-h-[100dvh] w-full flex-col text-base-900 dark:text-base-100"
		aria-label={$i18n.t('Voice call')}
		data-chat-id={chatId}
	>
		<header class="flex shrink-0 items-center justify-between gap-2 px-3 pt-2">
			<p class="min-w-0 truncate ps-2 text-sm font-medium">{model?.name ?? ''}</p>
			<VoiceMenu
				{voice}
				fixed={!!model?.info?.meta?.tts?.voice}
				interruption={canInterrupt}
				on:voice={({ detail }) => changeVoice(detail)}
				on:interruption={({ detail }) => changeInterruption(detail)}
			/>
		</header>

		<div class="flex min-h-0 flex-1 flex-col items-center justify-center gap-5 px-4 py-3">
			{#if camera}
				<div class="relative min-h-0 w-full flex-1">
					<video
						bind:this={videoElement}
						autoplay
						playsinline
						class="h-full w-full rounded-2xl bg-base-100 object-cover dark:bg-base-900"
					></video>
					<div class="absolute end-3 top-3">
						<VideoInputMenu
							devices={videoInputDevices}
							on:change={async ({ detail }) => {
								selectedVideoInputDeviceId = detail;
								localStorage.setItem('selectedVideoInputDeviceId', detail);
								stopVideoStream();
								await startVideoStream();
							}}
						>
							<button
								type="button"
								class="min-h-11 cursor-pointer rounded-full bg-black/60 px-4 text-sm text-white transition-colors duration-150 hover:bg-black/75 focus-visible:outline-2 focus-visible:outline-white"
							>
								{$i18n.t('Switch camera')}
							</button>
						</VideoInputMenu>
					</div>
				</div>
			{:else}
				<button
					type="button"
					class="rounded-3xl focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-blue-500 {assistantBusy
						? 'cursor-pointer'
						: 'cursor-default'} {showAvatar ? 'relative min-h-40 w-full flex-1' : ''}"
					disabled={!assistantBusy}
					aria-label={$i18n.t('Stop speaking')}
					on:click={() => interrupt()}
				>
					{#if showAvatar && avatar}
						{@const selectedAvatar = avatar}
						{#key selectedAvatar.file_id}
							<div
								class="absolute inset-0"
								class:invisible={readyAvatar !== selectedAvatar.file_id}
							>
								<VoiceAvatar
									bind:this={avatarView}
									config={selectedAvatar}
									{speaking}
									listening={hearing}
									level={outputLevel}
									active={!destroyed && $voiceCall}
									on:ready={() => {
										readyAvatar = selectedAvatar.file_id;
									}}
									on:error={() => {
										failedAvatar = selectedAvatar.file_id;
									}}
								/>
							</div>
						{/key}
						{#if readyAvatar !== selectedAvatar.file_id}
							<div class="absolute inset-0 grid place-items-center" role="status">
								<Spinner className="size-6 text-base-400 dark:text-base-500" />
								<span class="sr-only">{$i18n.t('Loading avatar...')}</span>
							</div>
						{/if}
					{:else if emoji}
						<span class="grid size-40 place-items-center text-8xl" aria-hidden="true">{emoji}</span>
					{:else}
						<VoiceOrb
							{speaking}
							thinking={!speaking && (assistantBusy || sending || transcribing > 0)}
							level={speaking ? outputLevel : inputLevel}
							muted={!speaking && !assistantBusy && (muted || microphone !== 'ready')}
						/>
					{/if}
				</button>
			{/if}

			<div class="flex shrink-0 flex-col items-center gap-1 text-center">
				<p class="text-base font-medium" role="status" aria-live="polite">{status}</p>
				<div class="flex min-h-11 items-center">
					{#if assistantBusy}
						<button
							type="button"
							class="flex min-h-11 cursor-pointer items-center gap-2 rounded-full px-4 text-sm text-base-600 transition-colors duration-150 hover:bg-base-100 focus-visible:outline-2 focus-visible:outline-blue-500 dark:text-base-400 dark:hover:bg-base-800"
							on:click={() => interrupt()}
						>
							<Stop className="size-4" />
							{$i18n.t('Tap to interrupt')}
						</button>
					{:else if microphoneProblem}
						<div class="flex max-w-72 flex-col items-center" role="alert">
							<p class="text-sm text-base-600 dark:text-base-400">{microphoneProblem}</p>
							{#if microphone !== 'insecure'}
								<button
									type="button"
									class="min-h-11 cursor-pointer px-4 text-sm font-medium underline-offset-4 hover:underline focus-visible:outline-2 focus-visible:outline-blue-500"
									on:click={listen}
								>
									{$i18n.t('Retry')}
								</button>
							{/if}
						</div>
					{:else if microphone === 'ready' && muted}
						<p class="text-sm text-base-600 dark:text-base-400">
							{$i18n.t('Unmute to continue')}
						</p>
					{:else if microphone === 'ready' && !heard && !transcribing}
						<p class="text-sm text-base-600 dark:text-base-400">
							{$i18n.t('Just talk. I answer when you pause.')}
						</p>
					{/if}
				</div>
			</div>
		</div>

		<!-- The height stays the same, so that the controls do not move under the finger. -->
		<div
			class="mx-auto flex h-36 w-full max-w-lg shrink-0 flex-col justify-end overflow-hidden px-6 text-center"
		>
			{#if heard}
				<p class="line-clamp-2 shrink-0 text-sm text-base-600 dark:text-base-400">
					<span class="font-medium">{$i18n.t('You')}:</span>
					{heard}
				</p>
			{/if}
			<!-- Older lines leave through the padding, where they fade. -->
			<div
				class="flex min-h-0 flex-col justify-end gap-1 overflow-hidden pt-3 text-base leading-relaxed text-pretty [mask-image:linear-gradient(to_bottom,transparent,black_0.75rem)]"
			>
				{#each captions as sentence, index (spoken.length - captions.length + index)}
					<p
						class="shrink-0 transition-colors duration-200 motion-reduce:transition-none {speaking &&
						index < captions.length - 1
							? 'text-base-500'
							: ''}"
					>
						{sentence}
					</p>
				{/each}
			</div>
		</div>

		<footer
			class="flex shrink-0 items-start justify-center gap-1 px-3 pt-4 pb-[max(1.25rem,env(safe-area-inset-bottom))]"
		>
			<CallButton
				label={$i18n.t('Camera')}
				tone={camera ? 'active' : 'neutral'}
				pressed={camera}
				onclick={() => (camera ? stopCamera() : startCamera())}
			>
				<Camera />
			</CallButton>
			<CallButton
				label={muted ? $i18n.t('Unmute') : $i18n.t('Mute')}
				title={`${muted ? $i18n.t('Unmute') : $i18n.t('Mute')} (M)`}
				tone={muted ? 'active' : 'neutral'}
				pressed={muted}
				disabled={microphone !== 'ready'}
				onclick={toggleMute}
			>
				<span class="relative grid">
					<Mic />
					{#if muted}
						<svg
							class="absolute inset-0"
							viewBox="0 0 24 24"
							fill="none"
							stroke="currentColor"
							stroke-width="1.5"
							stroke-linecap="round"
							aria-hidden="true"><path d="m3 3 18 18" /></svg
						>
					{/if}
				</span>
			</CallButton>
			<CallButton label={$i18n.t('End call')} tone="danger" onclick={endCall}>
				<XMark />
			</CallButton>
		</footer>
	</section>
{/if}
