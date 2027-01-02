import type { CommunityWindow, TopicExample } from "./campusStats";
import { p, requestJson } from "./guards";

const angles: readonly [string, RegExp][] = [
  ["时间安排", /时间|几点|什么时候|截止|末班|时刻表/],
  ["地点路线", /哪里|在哪|地点|路线|站点|怎么走/],
  ["复习资料", /资料|往年卷|历年|真题|笔记|题库/],
  ["考核评分", /给分|评分|分数|考核|绩点|难度/],
  ["选课名额", /扩课|余量|名额|选不上|强选/],
  ["组队", /组队|队友|搭子/],
  ["经验评价", /经验|评价|推荐|怎么样|体验/],
  ["操作方法", /怎么|如何|流程|步骤/],
];

export interface DigestTopic {
  name: string;
  count: number;
  summary: string;
  posts: TopicExample[];
}

export function digestTopics(period: CommunityWindow): DigestTopic[] {
  const topics: DigestTopic[] = [];
  const used = new Set<string>();
  for (const theme of period.themes) {
    const examples = theme.examples.filter(post => !used.has(post.url));
    if (!examples.length) continue;
    const posts: TopicExample[] = [];
    const labels: string[] = [];
    for (const post of examples) {
      const angle = angles.find(([label, pattern]) => !labels.includes(label) && pattern.test(post.title));
      if (!angle) continue;
      posts.push(post);
      labels.push(angle[0]);
      if (posts.length === 3) break;
    }
    for (const post of examples) {
      if (posts.length === 3) break;
      if (!posts.includes(post)) posts.push(post);
    }
    for (const post of posts) used.add(post.url);
    topics.push({ name: theme.name, count: theme.count, summary: labels.join("、"), posts });
    if (topics.length === 3) break;
  }
  return topics;
}

export function summarizeTopics(topics: DigestTopic[]) {
  const groups = topics.map(topic => topic.posts.map(post => post.title));
  return requestJson("/api/v1/insights/community-digest",
    p.object("CommunityDigest", { summaries: p.strList("summaries") }), { jsonBody: { groups } });
}
