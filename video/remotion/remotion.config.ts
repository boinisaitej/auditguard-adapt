import { Config } from "@remotion/cli/config";

// Remotion's own headless-browser download is blocked on some networks; on Windows, use Edge.
const EDGE = "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe";
if (process.platform === "win32") {
  Config.setBrowserExecutable(EDGE);
}
Config.setVideoImageFormat("jpeg");
Config.setConcurrency(4);
