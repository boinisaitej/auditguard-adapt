import { Composition, staticFile } from "remotion";
import { Explainer, type VideoData } from "./Explainer";
import { LinkedIn, type LiData } from "./LinkedIn";
import { DemoVideo, type DemoData } from "./DemoVideo";

const FPS = 30;

const framesOf = (scenes: { seconds: number }[]) => scenes.reduce((n, s) => n + Math.round(s.seconds * FPS), 0);

export const RemotionRoot: React.FC = () => (
  <>
    {/* scenes.json / linkedin.json are written by `python video/make_video.py --remotion --linkedin` */}
    <Composition
      id="Explainer"
      component={Explainer}
      width={1920}
      height={1080}
      fps={FPS}
      durationInFrames={FPS * 60}
      defaultProps={{ data: null as VideoData | null }}
      calculateMetadata={async () => {
        const data: VideoData = await fetch(staticFile("scenes.json")).then((r) => r.json());
        return { durationInFrames: framesOf(data.scenes), props: { data } };
      }}
    />
    <Composition
      id="LinkedIn"
      component={LinkedIn}
      width={1080}
      height={1350}
      fps={FPS}
      durationInFrames={FPS * 60}
      defaultProps={{ data: null as LiData | null }}
      calculateMetadata={async () => {
        const data: LiData = await fetch(staticFile("linkedin.json")).then((r) => r.json());
        return { durationInFrames: framesOf(data.scenes), props: { data } };
      }}
    />
    {/* demo.json is written by `python video/record_demo.py` + `python video/make_demo_video.py` */}
    <Composition
      id="DemoVideo"
      component={DemoVideo}
      width={1920}
      height={1080}
      fps={FPS}
      durationInFrames={FPS * 60}
      defaultProps={{ data: null as DemoData | null }}
      calculateMetadata={async () => {
        const data: DemoData = await fetch(staticFile("demo.json")).then((r) => r.json());
        return { durationInFrames: framesOf(data.scenes), props: { data } };
      }}
    />
    {/* hackathon.json is written by `python video/make_hackathon_video.py` */}
    <Composition
      id="Hackathon"
      component={DemoVideo}
      width={1920}
      height={1080}
      fps={FPS}
      durationInFrames={FPS * 60}
      defaultProps={{ data: null as DemoData | null }}
      calculateMetadata={async () => {
        const data: DemoData = await fetch(staticFile("hackathon.json")).then((r) => r.json());
        return { durationInFrames: framesOf(data.scenes), props: { data } };
      }}
    />
  </>
);
