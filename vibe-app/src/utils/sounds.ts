import { createAudioPlayer, setAudioModeAsync } from "expo-audio";

export type SoundKind =
  | "success"
  | "xp"
  | "badge"
  | "streak"
  | "win"
  | "defeat"
  | "like"
  | "star";

const SOURCES: Record<SoundKind, number> = {
  success: require("../../assets/sounds/success.wav"),
  xp: require("../../assets/sounds/xp.wav"),
  badge: require("../../assets/sounds/badge.wav"),
  streak: require("../../assets/sounds/streak.wav"),
  win: require("../../assets/sounds/win.wav"),
  defeat: require("../../assets/sounds/defeat.wav"),
  like: require("../../assets/sounds/like.wav"),
  star: require("../../assets/sounds/star.wav"),
};

const players = new Map<SoundKind, ReturnType<typeof createAudioPlayer>>();
let modeConfigured = false;

async function configureAudioMode() {
  if (modeConfigured) return;
  modeConfigured = true;
  try {
    await setAudioModeAsync({
      playsInSilentMode: true,
      shouldPlayInBackground: false,
    });
  } catch {
    // Sound effects are nice-to-have; haptics/celebrations should still work.
  }
}

export async function playSound(kind: SoundKind) {
  await configureAudioMode();
  try {
    let player = players.get(kind);
    if (!player) {
      player = createAudioPlayer(SOURCES[kind]);
      players.set(kind, player);
    }
    await player.seekTo(0);
    player.play();
  } catch {
    // Ignore native audio errors so feedback overlays never crash the app.
  }
}
