import { StudentAccountEntrance } from "./student-account-entrance";

const NAV_ITEMS = [
  { href: "/gallery", label: "作品展厅" },
  { href: "/inspiration", label: "灵感卡" },
  { href: "/projects", label: "我的作品" },
  { href: "/courses", label: "我的课程" },
];

/**
 * 学生端顶部导航。首页、灵感卡、我的作品、我的课程共用同一条，
 * 学生在这几个页面之间可以随时切换，不用先绕回首页。
 * tone="dark" 用于深色底的页面。
 */
export function StudentTopBar({ active, tone = "light" }: { active?: string; tone?: "light" | "dark" }) {
  return (
    <header className={`kids-topbar kids-topbar--${tone}`}>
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
