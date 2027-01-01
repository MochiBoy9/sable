// The small window for urgent alerts. It is the only thing of Sable that may sit above other windows.
import { S, $, listen, on, act, alertCards } from "./core.js";
document.documentElement.style.setProperty("--accent", S.config.look.accent);
const draw = () => { alertCards($("alerts"), S.alerts); act("popup_height", { height: $("alerts").offsetHeight }); };
on("alerts all", draw);
draw();
listen();
