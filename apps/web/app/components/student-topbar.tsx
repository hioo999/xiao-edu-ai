import { StudentAccountEntrance } from "./student-account-entrance";

const NAV_ITEMS = [
  { href: "/gallery", label: "作品展厅" },
  { href: "/inspiration", label: "灵感卡" },
  { href: "/projects", label: "我的作品" },
  { href: "/courses", label: "我的课程" },
  // 设置放导航里，不单独做一个胶囊：390 宽时多一个胶囊会把顶栏挤成三行。
  { href: "/settings", label: "设置" },
];

/**
 * 学生端顶部导航。首页、灵感卡、我的作品、我的课程共用同一条，
 * 学生在这几个页面之间可以随时切换，不用先绕回首页。
 */
export function StudentTopBar({ active }: { active?: string }) {
  return (
    <header className="kids-topbar">
      <a className="kids-brand" href="/"><span aria-hidden="true">✦</span>星芽 AI 创作岛</a>
      <nav aria-label="学生端主导航">
        {NAV_ITEMS.map((item) => (
          <a key={item.href} href={item.href} aria-current={active === item.href ? "page" : undefined}>{item.label}</a>
        ))}
      </nav>
      <StudentAccountEntrance />
    </header>
  );
}
