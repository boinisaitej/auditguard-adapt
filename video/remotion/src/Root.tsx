import { Composition, staticFile } from "remotion";
import { Explainer, type VideoData } from "./Explainer";

const FPS = 30;

export const RemotionRoot: React.FC = () => (
  <Composition
    id="Explainer"
    component={Explainer}
    width={1920}
    height={1080}
    fps={FPS}
    durationInFrames={FPS * 60}
    defaultProps={{ data: null as VideoData | null }}
    // scenes.json is written by `python video/make_video.py --remotion` (slides, narration, real results)
    calculateMetadata={async () => {
      const data: VideoData = await fetch(staticFile("scenes.json")).then((r) => r.json());
      const frames = data.scenes.reduce((n, s) => n + Math.round(s.seconds * FPS), 0);
      return { durationInFrames: frames, props: { data } };
    }}
  />
);
