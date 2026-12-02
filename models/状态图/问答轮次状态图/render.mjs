// Codex-assisted rendering; human review pending in the companion document.
import { readFileSync, writeFileSync } from "node:fs";
import { render } from "pele";

const input = process.argv[2];
if (!input?.endsWith(".mmd")) throw new Error("Usage: node render.mjs /path/to/chart.mmd");
const diagram = readFileSync(input, "utf8");
const { svg } = render(diagram, {
  limit: 1_000_000, outputLimit: 8_000_000, maxEdges: 10_000,
  fontFamily: '"Microsoft YaHei", "PingFang SC", "Noto Sans CJK SC", sans-serif',
  fontSize: 18, padding: 32,
});
const palette = {
  检索并逐项查证: ["#edf4fd", "#769bc2"],
  完整回答并附引用: ["#eaf6f1", "#519682"],
  "部分回答，地点待核实": ["#fff2df", "#c49245"],
  "部分回答，其余暂未确认": ["#f2efeb", "#a79986"],
  拒答并提供求助入口: ["#f2edf9", "#9780b6"],
};
const stateColors = [...diagram.matchAll(/^\s*(\w+): (.+)$/gm)].map(([, id, label]) => {
  const colors = palette[label];
  return colors ? `.pele [data-id="${id}"] rect { fill: ${colors[0]}; stroke: ${colors[1]}; }` : "";
}).join("\n");
const theme = `<style>
.pele {
  --pele-font: "Microsoft YaHei", "PingFang SC", "Noto Sans CJK SC", sans-serif;
  --pele-bg: #f5f8fc;
  --pele-fg: #172c43;
  --pele-muted: #53677d;
  --pele-line: #6c8098;
  --pele-surface: #ffffff;
  --pele-surface-alt: #edf3fa;
  --pele-border: #bacbdc;
}
.pele .blue rect { fill: #edf4fd; stroke: #769bc2; }
.pele .teal rect { fill: #eaf6f1; stroke: #519682; }
.pele .orange rect { fill: #fff2df; stroke: #c49245; }
.pele .tan rect { fill: #f2efeb; stroke: #a79986; }
.pele .purple rect { fill: #f2edf9; stroke: #9780b6; }
${stateColors}
.pele .breaks rect { fill: #ffecee !important; stroke: #dc2943 !important; }
.pele .mayBreak rect { fill: #fff3e6 !important; stroke: #e8730c !important; }
.pele .bugPath rect { stroke: #1680f3 !important; stroke-width: 2.5px !important; }
</style><rect width="100%" height="100%" fill="#f5f8fc"/>`;
writeFileSync(input.replace(/\.mmd$/, ".svg"), svg.replace(/^(<svg[^>]*>)/, `$1${theme}`));
