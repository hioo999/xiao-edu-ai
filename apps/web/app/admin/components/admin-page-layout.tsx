import { ReactNode } from "react";

/**
 * 后台页头：一行说清「这是什么页 + 能干什么」。
 *
 * `eyebrow` 保留只为兼容既有调用点，不再渲染 —— 侧栏已经写着模块名，
 * 顶栏面包屑又写一遍，第三遍再摆一行全大写小字，只是把列表往下推 20px。
 * `description` 收成标题右侧的一句灰字，长文只留一行，完整说明放 title 里随 hover 看。
 */
export function AdminPageLayout({ eyebrow, title, description, actions, children }: {
  eyebrow?: string;
  title: string;
  description: string;
  actions?: ReactNode;
  children: ReactNode;
}) {
  void eyebrow;
  return (
    <main className="admin-page admin-page-layout">
      <header className="admin-page-layout__header">
        <div className="admin-page-layout__copy">
          <h1>{title}</h1>
          <p title={description}>{description}</p>
        </div>
        {actions && <div className="admin-page-layout__actions">{actions}</div>}
      </header>
      <div className="admin-page-layout__body">{children}</div>
    </main>
  );
}

export function AdminSection({ title, description, toolbar, children, className = "" }: {
  title: string;
  description?: string;
  toolbar?: ReactNode;
  children: ReactNode;
  className?: string;
}) {
  return <section className={`admin-section admin-panel ${className}`.trim()}><div className="admin-section__header"><div><h2>{title}</h2>{description && <p>{description}</p>}</div>{toolbar && <div className="admin-section__toolbar">{toolbar}</div>}</div><div className="admin-section__content">{children}</div></section>;
}

export function AdminToolbar({ children }: { children: ReactNode }) {
  return <div className="admin-toolbar">{children}</div>;
}
