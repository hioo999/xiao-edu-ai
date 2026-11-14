import { CreativeIslandHero } from "./components/creative-island-hero";
import { StudentShowcase } from "./components/student-showcase";
import { StudentTopBar } from "./components/student-topbar";

export default function StudentHomePage() {
  return <main className="kids-home"><StudentTopBar active="/" /><section className="kids-hero"><CreativeIslandHero /></section><section className="kids-mission"><div aria-hidden="true">🎒</div><p><strong>今日小任务：给校园小花做一张会说话的海报</strong><span>3 个小步骤 · 预计 15 分钟 · 完成收集一枚星星</span></p><a href="/inspiration">开始任务</a></section><StudentShowcase /></main>;
}
