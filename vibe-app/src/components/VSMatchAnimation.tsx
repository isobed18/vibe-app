import React, { useEffect, useRef, useState } from "react";
import {
  View,
  Text,
  Modal,
  StyleSheet,
  Dimensions,
  Animated,
  TouchableOpacity,
  ActivityIndicator,
} from "react-native";
import { VideoView, useVideoPlayer } from "expo-video";
import LottieView from "lottie-react-native";
import * as Haptics from "expo-haptics";
import { Ionicons } from "@expo/vector-icons";
import { COLORS, normalizeMediaUrl } from "../constants/config";
import { battlesApi } from "../services/api";
import { RankAvatar, rankLabel } from "./RankAvatar";

const { width: SW, height: SH } = Dimensions.get("window");

function MatchVideo({ uri }: { uri: string }) {
  const player = useVideoPlayer(uri, (p) => {
    p.loop = true;
    p.muted = true;
  });

  useEffect(() => {
    player.play();
  }, [player]);

  return <VideoView player={player} style={s.video} contentFit="cover" />;
}

type VSMatchAnimationProps = {
  visible: boolean;
  matchupId: string | null;
  onClose: () => void;
};

export default function VSMatchAnimation({
  visible,
  matchupId,
  onClose,
}: VSMatchAnimationProps) {
  const [loading, setLoading] = useState(true);
  const [matchData, setMatchData] = useState<any>(null);

  // Animations
  const leftAnim = useRef(new Animated.Value(-SW / 2)).current;
  const rightAnim = useRef(new Animated.Value(SW / 2)).current;
  const vsScale = useRef(new Animated.Value(0)).current;
  const splitFade = useRef(new Animated.Value(0)).current;

  useEffect(() => {
    if (!visible || !matchupId) {
      setMatchData(null);
      setLoading(true);
      return;
    }

    let isMounted = true;

    const loadMatch = async () => {
      try {
        const { data } = await battlesApi.get(matchupId);
        if (isMounted) {
          setMatchData(data);
          setLoading(false);
          startAnimation();
        }
      } catch (err) {
        console.error("Failed to load match for animation", err);
        if (isMounted) onClose();
      }
    };

    loadMatch();

    return () => {
      isMounted = false;
    };
  }, [visible, matchupId]);

  const startAnimation = () => {
    // Reset values
    leftAnim.setValue(-SW / 2);
    rightAnim.setValue(SW / 2);
    vsScale.setValue(0);
    splitFade.setValue(0);

    // Sequence
    Animated.sequence([
      // 1. User avatars slide in
      Animated.parallel([
        Animated.spring(leftAnim, { toValue: 0, useNativeDriver: true, tension: 40, friction: 7 }),
        Animated.spring(rightAnim, { toValue: 0, useNativeDriver: true, tension: 40, friction: 7 }),
      ]),
      // 2. VS badge pops in
      Animated.spring(vsScale, { toValue: 1, useNativeDriver: true, bounciness: 12 }),
      // 3. Show videos split screen after delay
      Animated.delay(1000),
      Animated.timing(splitFade, { toValue: 1, duration: 600, useNativeDriver: true }),
    ]).start();

    // Trigger haptics sequence
    setTimeout(() => Haptics.impactAsync(Haptics.ImpactFeedbackStyle.Medium), 100);
    setTimeout(() => Haptics.impactAsync(Haptics.ImpactFeedbackStyle.Medium), 300);
    setTimeout(() => {
      Haptics.notificationAsync(Haptics.NotificationFeedbackType.Success);
    }, 600);
  };

  if (!visible) return null;

  const challenger = matchData?.challenger_post;
  const opponent = matchData?.opponent_post;

  return (
    <Modal visible={visible} transparent animationType="fade">
      <View style={s.overlay}>
        {loading ? (
          <View style={s.center}>
            <ActivityIndicator color={COLORS.primary} size="large" />
            <Text style={s.loadingText}>Düello Hazırlanıyor...</Text>
          </View>
        ) : (
          <View style={s.container}>
            {/* Header info */}
            <View style={s.vibeHeader}>
              <Text style={s.versusTitle}>⚔️ RAKİP BULUNDU ⚔️</Text>
              <Text style={s.vibePrompt}>
                {matchData?.vibe_emoji ?? "🎨"} {matchData?.vibe_prompt ?? "Vibe"}
              </Text>
            </View>

            {/* Split Video Background (Fades in) */}
            <Animated.View style={[s.splitVideoContainer, { opacity: splitFade }]}>
              <View style={s.sideVideo}>
                {challenger?.video_url && (
                  <MatchVideo uri={normalizeMediaUrl(challenger.video_url) ?? challenger.video_url} />
                )}
              </View>
              <View style={s.sideVideo}>
                {opponent?.video_url && (
                  <MatchVideo uri={normalizeMediaUrl(opponent.video_url) ?? opponent.video_url} />
                )}
              </View>
            </Animated.View>

            {/* Avatars / Names Slide in Overlay */}
            <View style={s.introOverlay}>
              {/* Left Side: Challenger */}
              <Animated.View style={[s.sideCard, { transform: [{ translateX: leftAnim }] }]}>
                <RankAvatar
                  tier={challenger?.rank_tier}
                  avatarUrl={challenger?.avatar_url}
                  username={challenger?.username}
                  size={132}
                  animated
                />
                <Text style={s.usernameBig}>@{challenger?.username ?? "Oyuncu 1"}</Text>
                <Text style={s.rankTiny}>{rankLabel(challenger?.rank_tier)}</Text>
              </Animated.View>

              {/* Right Side: Opponent */}
              <Animated.View style={[s.sideCard, { transform: [{ translateX: rightAnim }] }]}>
                <RankAvatar
                  tier={opponent?.rank_tier}
                  avatarUrl={opponent?.avatar_url}
                  username={opponent?.username}
                  size={132}
                  animated
                />
                <Text style={s.usernameBig}>@{opponent?.username ?? "Oyuncu 2"}</Text>
                <Text style={s.rankTiny}>{rankLabel(opponent?.rank_tier)}</Text>
              </Animated.View>
            </View>

            {/* VS overlay — animated Lottie badge */}
            <Animated.View style={[s.vsLottieWrap, { transform: [{ scale: vsScale }] }]} pointerEvents="none">
              <LottieView
                source={require("../../assets/lottie/versus.json")}
                autoPlay
                loop
                style={s.vsLottie}
              />
            </Animated.View>

            {/* Bottom action button */}
            <Animated.View style={[s.bottomBar, { opacity: splitFade }]}>
              <TouchableOpacity style={s.actionButton} onPress={onClose}>
                <Text style={s.actionButtonText}>Oylamaya Başla ⚔️</Text>
              </TouchableOpacity>
            </Animated.View>
          </View>
        )}
      </View>
    </Modal>
  );
}

const s = StyleSheet.create({
  overlay: {
    flex: 1,
    backgroundColor: "rgba(0, 0, 0, 0.95)",
    justifyContent: "center",
    alignItems: "center",
  },
  center: {
    alignItems: "center",
    gap: 16,
  },
  loadingText: {
    color: "#fff",
    fontSize: 16,
    fontWeight: "700",
  },
  container: {
    flex: 1,
    width: "100%",
    height: "100%",
    position: "relative",
    justifyContent: "center",
  },
  vibeHeader: {
    position: "absolute",
    top: 60,
    left: 0,
    right: 0,
    alignItems: "center",
    zIndex: 30,
  },
  versusTitle: {
    color: COLORS.primary,
    fontSize: 22,
    fontWeight: "900",
    letterSpacing: 2,
    textShadowColor: "rgba(0,0,0,0.8)",
    textShadowOffset: { width: 0, height: 2 },
    textShadowRadius: 4,
  },
  vibePrompt: {
    color: "#fff",
    fontSize: 16,
    fontWeight: "700",
    marginTop: 6,
    backgroundColor: "rgba(0,0,0,0.6)",
    paddingVertical: 6,
    paddingHorizontal: 16,
    borderRadius: 20,
    borderWidth: 1,
    borderColor: "rgba(255,255,255,0.2)",
  },
  splitVideoContainer: {
    ...StyleSheet.absoluteFillObject,
    flexDirection: "row",
    zIndex: 10,
  },
  sideVideo: {
    flex: 1,
    height: "100%",
    backgroundColor: "#050505",
    borderWidth: 0.5,
    borderColor: "rgba(255,255,255,0.1)",
  },
  video: {
    width: "100%",
    height: "100%",
  },
  introOverlay: {
    ...StyleSheet.absoluteFillObject,
    flexDirection: "row",
    zIndex: 20,
  },
  sideCard: {
    flex: 1,
    justifyContent: "center",
    alignItems: "center",
    paddingHorizontal: 10,
  },
  avatarBig: {
    width: 90,
    height: 90,
    borderRadius: 45,
    backgroundColor: COLORS.primary,
    alignItems: "center",
    justifyContent: "center",
    borderWidth: 3,
    borderColor: "#fff",
    shadowColor: "#000",
    shadowOffset: { width: 0, height: 4 },
    shadowOpacity: 0.4,
    shadowRadius: 6,
    elevation: 8,
    marginBottom: 14,
  },
  avatarBigText: {
    color: "#fff",
    fontSize: 36,
    fontWeight: "800",
  },
  usernameBig: {
    color: "#fff",
    fontSize: 16,
    fontWeight: "800",
    textShadowColor: "rgba(0,0,0,0.8)",
    textShadowOffset: { width: 0, height: 2 },
    textShadowRadius: 4,
    backgroundColor: "rgba(0,0,0,0.4)",
    paddingVertical: 4,
    paddingHorizontal: 10,
    borderRadius: 12,
  },
  rankTiny: {
    color: "rgba(255,255,255,0.86)",
    fontSize: 12,
    fontWeight: "900",
    marginTop: 6,
    backgroundColor: "rgba(0,0,0,0.45)",
    paddingHorizontal: 10,
    paddingVertical: 4,
    borderRadius: 999,
  },
  vsCircle: {
    position: "absolute",
    left: "50%",
    top: "50%",
    marginLeft: -35,
    marginTop: -35,
    width: 70,
    height: 70,
    borderRadius: 35,
    backgroundColor: "#ef4444",
    alignItems: "center",
    justifyContent: "center",
    zIndex: 25,
    borderWidth: 4,
    borderColor: "#fff",
    shadowColor: "#000",
    shadowOffset: { width: 0, height: 6 },
    shadowOpacity: 0.5,
    shadowRadius: 8,
    elevation: 10,
  },
  vsText: {
    color: "#fff",
    fontWeight: "900",
    fontSize: 24,
    fontStyle: "italic",
  },
  vsLottieWrap: {
    position: "absolute",
    left: "50%",
    top: "50%",
    marginLeft: -80,
    marginTop: -80,
    width: 160,
    height: 160,
    alignItems: "center",
    justifyContent: "center",
    zIndex: 25,
  },
  vsLottie: { width: 160, height: 160 },
  bottomBar: {
    position: "absolute",
    bottom: 50,
    left: 20,
    right: 20,
    zIndex: 30,
    alignItems: "center",
  },
  actionButton: {
    backgroundColor: COLORS.primary,
    paddingVertical: 14,
    paddingHorizontal: 36,
    borderRadius: 30,
    shadowColor: COLORS.primary,
    shadowOffset: { width: 0, height: 4 },
    shadowOpacity: 0.4,
    shadowRadius: 8,
    elevation: 6,
  },
  actionButtonText: {
    color: "#fff",
    fontSize: 16,
    fontWeight: "800",
    letterSpacing: 0.5,
  },
});
