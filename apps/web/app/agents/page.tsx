"use client";

import { useEffect, useRef, useState } from "react";
import { ArrowUpRight, Bot, Inbox, Plus, Send, Sparkles, Trash2 } from "lucide-react";

import {
  chatWithAgent,
  currentSession,
  deleteStudentAgent,
  listAgents,
  listManagedAgentSessions,
  listStudentAgents,
  saveStudentAgent,
  type ManagedAgent,
  type ManagedAgentConversation,
  type ManagedAgentMessage,
  type SelectableTextModel,
  type StudentAgentProfile,
} from "../../src/api-client";
import { creationRequest, listAgentConversations } from "../../src/creation-api";
import { CreationHeader } from "../components/creation-header";
import { FormattedCreativeText } from "../components/formatted-creative-text";
import "./agent-market.css";

// 「全部」= 管理员在后台配好的智能体；「我的」= 学生自己在前面创建的智能体。
const CATEGORY_ICON: Record<string, string> = {
  通用: "✨",
  故事写作: "📖",
  绘画灵感: "🎨",
  网页策划: "🧩",
  学习辅导: "📚",
};

const CATEGORIES = ["通用", "故事写作", "绘画灵感", "网页策划", "学习辅导"];

const CAPABILITIES = [
  { value: "text", label: "文字回答" },
  { value: "html", label: "网页与小游戏" },
  { value: "image", label: "画面描述" },
  { value: "video", label: "视频脚本" },
  { value: "music", label: "歌词" },
] as const;

const TEMPLATES = [
  { name: "故事精灵", category: "故事写作", capability: "text", instructions: "你是童话作家。根据我的主题直接写出适合小学生的短故事，有标题、开头、转折和温暖的结尾。" },
  { name: "口算小教练", category: "学习辅导", capability: "text", instructions: "你是小学数学老师。先用一句话说清题目，再一步一步算，每一步都写出来，最后检查一遍答案；算错时指出错在哪一步。" },
  { name: "网页魔法师", category: "网页策划", capability: "html", instructions: "你是网页创作老师。把我的描述做成能直接试玩的单文件网页，按钮大、配色活泼，保持原来的主题和互动。" },
  { name: "神笔画家", category: "绘画灵感", capability: "image", instructions: "你是儿童绘本画家。把我的主题变成画面，补充主角、动作、环境和温暖的颜色。" },
] as const;

const QUICK_START: Record<string, string[]> = {
  text: ["帮我写一篇关于秋天的小学作文", "用三年级的语言讲讲什么是比喻"],
  html: ["做一个打地鼠小游戏", "做一个能翻页的生日贺卡"],
  image: ["画一只在月球上散步的猫", "画一张秋天的校园海报"],
  video: ["把《小马过河》改成 30 秒短视频", "拍一段介绍我家的镜头脚本"],
  music: ["写一首关于友谊的儿歌", "给运动会写一段加油歌词"],
};

type Selection =
  | { kind: "market"; agent: ManagedAgent }
  | { kind: "mine"; agent: StudentAgentProfile };

type CreateDraft = {
  name: string;
  instructions: string;
  description: string;
  category: string;
  capability: "text" | "html" | "image" | "video" | "music";
  providerId: string;
};

const blankDraft: CreateDraft = { name: "", instructions: "", description: "", category: "通用", capability: "text", providerId: "" };

export default function AgentHubPage() {
  const [tab, setTab] = useState<"all" | "mine">("all");
  const [market, setMarket] = useState<ManagedAgent[]>([]);
  const [mine, setMine] = useState<StudentAgentProfile[]>([]);
  const [models, setModels] = useState<SelectableTextModel[]>([]);
  const [selection, setSelection] = useState<Selection | null>(null);
  const [mode, setMode] = useState<"chat" | "create">("chat");
  const [messages, setMessages] = useState<ManagedAgentMessage[]>([]);
  const [mineCapability, setMineCapability] = useState<string>("text");
  const [sessions, setSessions] = useState<ManagedAgentConversation[]>([]);
  const [conversationId, setConversationId] = useState("");
  const [draft, setDraft] = useState("");
  const [status, setStatus] = useState("");
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [signedIn, setSignedIn] = useState(false);
  const [elapsed, setElapsed] = useState(0);
  const [createDraft, setCreateDraft] = useState<CreateDraft>(blankDraft);
  const [saving, setSaving] = useState(false);
  const [createError, setCreateError] = useState("");

  const startedAt = useRef(0);
  const loadSeq = useRef(0);
  const chatRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const session = currentSession();
    if (!session) {
      setStatus("请用老师分配的平台账号登录，登录后就能使用这些智能体。");
      setLoading(false);
      return;
    }
    setSignedIn(true);
    void Promise.all([
      listAgents(session.accessToken),
      listStudentAgents(session.accessToken).catch(() => [] as StudentAgentProfile[]),
      creationRequest<{ models: SelectableTextModel[] }>(session.accessToken, "/student-agents/options")
        .then((options) => options.models)
        .catch(() => [] as SelectableTextModel[]),
    ])
      .then(async ([published, saved, availableModels]) => {
        const visible = published.filter((agent) => agent.published);
        setMarket(visible);
        setMine(saved);
        setModels(availableModels);
        setCreateDraft((current) => ({ ...current, providerId: availableModels[0]?.providerId ?? "" }));

        // 从 /agents/<id> 跳过来时直接打开那一位；否则默认打开列表第一位。
        const requested = new URLSearchParams(window.location.search).get("agent") ?? "";
        const fromMarket = visible.find((agent) => agent.agentId === requested);
        const fromMine = saved.find((agent) => agent.agentId === requested);
        if (fromMine) {
          setTab("mine");
          await open({ kind: "mine", agent: fromMine }, session.accessToken);
        } else if (fromMarket) {
          await open({ kind: "market", agent: fromMarket }, session.accessToken);
        } else if (visible[0]) {
          await open({ kind: "market", agent: visible[0] }, session.accessToken);
        } else {
          setStatus("老师还没有发布智能体，可以先在「我的」里做一个自己的。");
        }
      })
      .catch((error) => setStatus(error instanceof Error ? error.message : "智能体暂时无法加载。"))
      .finally(() => setLoading(false));
  }, []);

  useEffect(() => {
    if (!busy) { setElapsed(0); return; }
    setElapsed(0);
    const timer = window.setInterval(() => setElapsed(Math.floor((Date.now() - startedAt.current) / 1000)), 500);
    return () => window.clearInterval(timer);
  }, [busy]);

  useEffect(() => {
    const node = chatRef.current;
    if (node) node.scrollTop = node.scrollHeight;
  }, [messages, busy]);

  async function open(next: Selection, token?: string) {
    const accessToken = token ?? currentSession()?.accessToken;
    if (!accessToken) return;
    const seq = ++loadSeq.current;
    setSelection(next);
    setMode("chat");
    setMessages([]);
    setSessions([]);
    setConversationId("");
    setDraft("");
    setStatus("正在打开…");
    try {
      const [history, settings] = await Promise.all([
        next.kind === "market"
          ? listManagedAgentSessions(accessToken, next.agent.agentId)
          : listAgentConversations(accessToken, next.agent.agentId),
        next.kind === "mine"
          ? creationRequest<{ capability: string }>(accessToken, `/student-agents/${encodeURIComponent(next.agent.agentId)}/settings`).catch(() => null)
          : Promise.resolve(null),
      ]);
      if (loadSeq.current !== seq) return;
      setMineCapability(settings?.capability ?? "text");
      setSessions(history);
      const latest = history[0];
      setConversationId(latest?.sessionId ?? "");
      setMessages(latest?.messages ?? []);
      setStatus(latest ? "已恢复上一次的对话，可以接着问。" : "");
    } catch (error) {
      if (loadSeq.current === seq) setStatus(error instanceof Error ? error.message : "这位智能体暂时打不开。");
    }
  }

  function switchTab(next: "all" | "mine") {
    setTab(next);
    setMode("chat");
    const firstMarket = market[0];
    const firstMine = mine[0];
    const empty = next === "all" ? !firstMarket : !firstMine;
    if (empty) {
      setSelection(null);
      setMessages([]);
      setSessions([]);
      setConversationId("");
      setStatus(next === "mine" ? "" : "老师还没有发布智能体。");
      return;
    }
    if (next === "all" && firstMarket) void open({ kind: "market", agent: firstMarket });
    if (next === "mine" && firstMine) void open({ kind: "mine", agent: firstMine });
  }

  async function send() {
    const session = currentSession();
    const text = draft.trim();
    if (!session || !selection || !text || busy) return;
    setBusy(true);
    setStatus("智能体正在按设定的提示词回答…");
    startedAt.current = Date.now();
    try {
      let conversation: ManagedAgentConversation;
      if (selection.kind === "market") {
        const result = await chatWithAgent(session.accessToken, selection.agent.agentId, {
          text,
          ...(conversationId ? { sessionId: conversationId } : {}),
        });
        conversation = result.conversation;
      } else {
        const sessionId = conversationId || (await creationRequest<{ sessionId: string }>(
          session.accessToken,
          `/student-agents/${encodeURIComponent(selection.agent.agentId)}/sessions`,
          "POST",
          {},
        )).sessionId;
        const result = await creationRequest<{ conversation: ManagedAgentConversation }>(
          session.accessToken,
          `/student-agents/sessions/${encodeURIComponent(sessionId)}/messages`,
          "POST",
          { text },
        );
        conversation = result.conversation;
      }
      setConversationId(conversation.sessionId);
      setMessages(conversation.messages);
      setSessions((current) => [conversation, ...current.filter((item) => item.sessionId !== conversation.sessionId)]);
      setDraft("");
      setStatus("已保存到这次对话，可以继续追问。");
    } catch (error) {
      setStatus(error instanceof Error ? error.message : "这次没有回答成功，可以再发一次。");
    } finally {
      setBusy(false);
    }
  }

  function newConversation() {
    setConversationId("");
    setMessages([]);
    setDraft("");
    setStatus("新对话已准备好，之前的对话还留在下拉框里。");
  }

  function startCreate() {
    setMode("create");
    setCreateError("");
    setCreateDraft({ ...blankDraft, providerId: models[0]?.providerId ?? "" });
  }

  async function submitCreate() {
    const session = currentSession();
    if (!session) { setCreateError("请先登录平台学生账号。"); return; }
    if (!createDraft.name.trim()) { setCreateError("先给它起个名字。"); return; }
    if (!createDraft.instructions.trim()) { setCreateError("提示词不能为空，它决定了这个智能体能做什么。"); return; }
    if (!createDraft.providerId) { setCreateError("老师还没有开启可用的文字模型。"); return; }
    setSaving(true);
    setCreateError("");
    try {
      const profile = await saveStudentAgent(session.accessToken, {
        name: createDraft.name.trim(),
        description: createDraft.description.trim(),
        category: createDraft.category,
        instructions: createDraft.instructions.trim(),
        providerId: createDraft.providerId,
      });
      await creationRequest(session.accessToken, `/student-agents/${encodeURIComponent(profile.agentId)}/settings`, "PUT", {
        capability: createDraft.capability,
        skillIds: [],
        mcpIds: [],
        knowledgeIds: [],
        runtime: "gateway",
      });
      setMine((current) => [profile, ...current.filter((item) => item.agentId !== profile.agentId)]);
      setTab("mine");
      await open({ kind: "mine", agent: profile }, session.accessToken);
      setStatus("智能体已创建，直接问它一个问题试试。");
    } catch (error) {
      setCreateError(error instanceof Error ? error.message : "创建没有完成，请重试。");
    } finally {
      setSaving(false);
    }
  }

  async function removeMine(target: StudentAgentProfile) {
    const session = currentSession();
    if (!session) return;
    if (!window.confirm(`删除「${target.name}」？删除后这个智能体就不能再用了。`)) return;
    try {
      await deleteStudentAgent(session.accessToken, target.agentId);
      const rest = mine.filter((item) => item.agentId !== target.agentId);
      setMine(rest);
      if (selection?.kind === "mine" && selection.agent.agentId === target.agentId) {
        if (rest[0]) await open({ kind: "mine", agent: rest[0] }, session.accessToken);
        else { setSelection(null); setMessages([]); setSessions([]); setConversationId(""); }
      }
      setStatus("已删除。");
    } catch (error) {
      setStatus(error instanceof Error ? error.message : "删除没有完成。");
    }
  }

  const current = selection?.agent;
  const list = tab === "all" ? market : mine;
  const capability = selection
    ? selection.kind === "market" ? selection.agent.capability : mineCapability
    : "text";
  const quickStart = QUICK_START[capability] ?? QUICK_START.text;

  return <main className="creation-surface agent-hub-page">
    <CreationHeader
      title="智能体中心"
      description="「全部」是老师配好的智能体，「我的」是你自己做的；点一下就能开始对话。"
      active="/agents"
    >
      <a href="/agents/my">完整设置 →</a>
    </CreationHeader>

    <div className="agent-hub">
      <section className="agent-hub__rail" aria-label="智能体列表">
        <div className="agent-hub__tabs" role="tablist" aria-label="智能体来源">
          <button type="button" role="tab" aria-selected={tab === "all"} onClick={() => switchTab("all")}>全部</button>
          <button type="button" role="tab" aria-selected={tab === "mine"} onClick={() => switchTab("mine")}>我的</button>
        </div>

        <div className="agent-hub__list" role="tabpanel">
          {loading && <p className="agent-hub__hint" role="status">正在读取智能体…</p>}

          {!loading && list.map((item) => {
            const isMarket = tab === "all";
            const key = item.agentId;
            const active = selection?.agent.agentId === key && selection.kind === (isMarket ? "market" : "mine");
            return <button
              type="button"
              key={`${tab}-${key}`}
              className="agent-hub__item"
              aria-current={active ? "true" : undefined}
              onClick={() => void open(isMarket ? { kind: "market", agent: item as ManagedAgent } : { kind: "mine", agent: item as StudentAgentProfile })}
            >
              <span className="agent-hub__icon" aria-hidden="true">
                {isMarket ? ((item as ManagedAgent).icon || "🤖") : (CATEGORY_ICON[(item as StudentAgentProfile).category] ?? "✨")}
              </span>
              <span className="agent-hub__label">
                <strong>{item.name}</strong>
              </span>
              {!isMarket && <span
                className="agent-hub__delete"
                role="button"
                tabIndex={0}
                aria-label={`删除${item.name}`}
                onClick={(event) => { event.stopPropagation(); void removeMine(item as StudentAgentProfile); }}
                onKeyDown={(event) => { if (event.key === "Enter" || event.key === " ") { event.preventDefault(); event.stopPropagation(); void removeMine(item as StudentAgentProfile); } }}
              ><Trash2 size={15} aria-hidden="true" /></span>}
            </button>;
          })}

          {!loading && !signedIn && (
            <p className="agent-hub__hint">还没登录。<a href="/login?next=%2Fagents">去登录 →</a></p>
          )}

          {!loading && signedIn && tab === "mine" && mine.length === 0 && (
            <div className="agent-hub__empty">
              <span className="agent-hub__empty-art" aria-hidden="true"><Inbox size={44} /></span>
              <p>快去创建你的第一个智能体吧</p>
              <small>写一段提示词，就能得到一个只做一件事的伙伴。</small>
            </div>
          )}

          {!loading && signedIn && tab === "all" && market.length === 0 && (
            <div className="agent-hub__empty">
              <span className="agent-hub__empty-art" aria-hidden="true"><Bot size={42} /></span>
              <p>老师还没有发布智能体</p>
              <small>先去「我的」做一个自己的。</small>
            </div>
          )}
        </div>

        <button type="button" className="agent-hub__create" onClick={startCreate} disabled={!signedIn}>
          <Plus size={18} aria-hidden="true" /> 创建智能体
        </button>
      </section>

      <section className="agent-hub__pane" aria-label={mode === "create" ? "创建智能体" : "智能体对话"}>
        {mode === "create" && <div className="agent-create">
          <header className="agent-create__head">
            <div>
              <h2>创建我的智能体</h2>
              <p>提示词决定它是什么：写「你是小学语文老师，只写记叙文」，它就成了作文智能体。</p>
            </div>
            <button type="button" className="agent-create__cancel" onClick={() => setMode("chat")}>取消</button>
          </header>

          <div className="agent-create__templates" aria-label="从模板开始">
            {TEMPLATES.map((template) => <button
              type="button"
              key={template.name}
              onClick={() => setCreateDraft((current) => ({
                ...current,
                name: template.name,
                category: template.category,
                capability: template.capability,
                instructions: template.instructions,
              }))}
            >{template.name}</button>)}
          </div>

          <label className="agent-create__field">
            <span>名称 *</span>
            <input
              value={createDraft.name}
              maxLength={40}
              placeholder="例如：口算小教练"
              onChange={(event) => setCreateDraft((current) => ({ ...current, name: event.target.value }))}
            />
          </label>

          <label className="agent-create__field agent-create__field--grow">
            <span>提示词 *<em>{createDraft.instructions.length}/3000</em></span>
            <textarea
              value={createDraft.instructions}
              maxLength={3000}
              rows={7}
              placeholder="告诉它身份、怎么回答、要遵守什么规则。"
              onChange={(event) => setCreateDraft((current) => ({ ...current, instructions: event.target.value }))}
            />
          </label>

          <div className="agent-create__row">
            <label className="agent-create__field">
              <span>类别</span>
              <select value={createDraft.category} onChange={(event) => setCreateDraft((current) => ({ ...current, category: event.target.value }))}>
                {CATEGORIES.map((category) => <option key={category} value={category}>{category}</option>)}
              </select>
            </label>
            <label className="agent-create__field">
              <span>输出形式</span>
              <select
                value={createDraft.capability}
                onChange={(event) => setCreateDraft((current) => ({ ...current, capability: event.target.value as CreateDraft["capability"] }))}
              >
                {CAPABILITIES.map((item) => <option key={item.value} value={item.value}>{item.label}</option>)}
              </select>
            </label>
            <label className="agent-create__field">
              <span>模型</span>
              <select value={createDraft.providerId} onChange={(event) => setCreateDraft((current) => ({ ...current, providerId: event.target.value }))}>
                <option value="">请选择老师开启的模型</option>
                {models.map((model) => <option key={model.providerId} value={model.providerId}>{model.name}</option>)}
              </select>
            </label>
          </div>

          <label className="agent-create__field">
            <span>简介（可选）</span>
            <input
              value={createDraft.description}
              maxLength={180}
              placeholder="一句话说明它擅长什么。"
              onChange={(event) => setCreateDraft((current) => ({ ...current, description: event.target.value }))}
            />
          </label>

          {createError && <p className="agent-create__error" role="alert">{createError}</p>}

          <div className="agent-create__actions">
            <button type="button" className="agent-create__submit" disabled={saving} onClick={() => void submitCreate()}>
              {saving ? "正在创建…" : "创建并开始对话"}
            </button>
            <a href="/agents/my">要模板、输出类型和更多设置？去完整设置 <ArrowUpRight size={14} aria-hidden="true" /></a>
          </div>
        </div>}

        {mode === "chat" && <>
          {current && <>
            <div className="agent-chat-head">
              <span className="agent-chat-head__icon" aria-hidden="true">
                {selection.kind === "market" ? (selection.agent.icon || "🤖") : (CATEGORY_ICON[selection.agent.category] ?? "✨")}
              </span>
              <div>
                <h2>{current.name}</h2>
                <p>{selection.kind === "market"
                  ? `${selection.agent.gradeRange} 年级 · ${selection.agent.description || "按老师设定的提示词回答"}`
                  : `${selection.agent.category || "我做的"} · 按我写的提示词回答`}</p>
              </div>
              <div className="agent-chat-head__tools">
                <select
                  aria-label="历史对话"
                  disabled={busy || sessions.length === 0}
                  value={conversationId}
                  onChange={(event) => {
                    const picked = sessions.find((item) => item.sessionId === event.target.value);
                    setConversationId(event.target.value);
                    setMessages(picked?.messages ?? []);
                    setStatus(picked ? "已切换到这次对话。" : "");
                  }}
                >
                  <option value="">{sessions.length ? "选择历史对话" : "还没有历史对话"}</option>
                  {sessions.map((item) => <option key={item.sessionId} value={item.sessionId}>{item.title || "未命名对话"}</option>)}
                </select>
                <button type="button" disabled={busy || !signedIn} onClick={newConversation}>＋ 新对话</button>
              </div>
            </div>

            <div className="agent-chat-log" ref={chatRef} aria-live="polite">
              {messages.length === 0 && !busy && (
                <div className="agent-chat-welcome">
                  <Bot size={38} aria-hidden="true" />
                  <h3>先告诉它你要做什么</h3>
                  <p>{selection.kind === "market" ? "它只做老师给它设定的那件事，说得越具体，结果越准。" : "它按你写的提示词回答，可以边聊边改提示词。"}</p>
                  <div className="agent-chat-quick">
                    {(selection.kind === "market" ? quickStart : []).map((example) => (
                      <button type="button" key={example} disabled={!signedIn} onClick={() => setDraft(example)}>{example}</button>
                    ))}
                  </div>
                </div>
              )}

              {messages.map((message, index) => (
                <div className={`agent-chat-message agent-chat-message--${message.role}`} key={`${message.role}-${index}`}>
                  <b>{message.role === "student" ? "我" : current.name}</b>
                  {message.role === "assistant"
                    ? <>
                      <FormattedCreativeText text={message.text} />
                      {capability === "html" && /<[a-z]/i.test(message.text) && (
                        <details className="agent-chat-preview">
                          <summary>在下面预览这个网页</summary>
                          <iframe title="智能体生成的网页" sandbox="allow-scripts" srcDoc={message.text} />
                        </details>
                      )}
                    </>
                    : <p>{message.text}</p>}
                </div>
              ))}

              {busy && (
                <div className="agent-chat-message agent-chat-message--assistant">
                  <b>{current.name}</b>
                  <p className="agent-chat-thinking">正在思考…已用 {elapsed} 秒，回答会出现在这里，请不要关闭页面。</p>
                </div>
              )}
            </div>

            <div className="agent-chat-composer">
              <p role="status">{status}</p>
              <label>
                <textarea
                  aria-label="想让它做什么"
                  value={draft}
                  disabled={busy || !signedIn}
                  maxLength={2000}
                  rows={3}
                  placeholder={`告诉${current.name}你想做什么…`}
                  onChange={(event) => setDraft(event.target.value)}
                  onKeyDown={(event) => { if (event.key === "Enter" && !event.shiftKey) { event.preventDefault(); void send(); } }}
                />
              </label>
              <button type="button" disabled={busy || !draft.trim() || !signedIn} onClick={() => void send()}>
                <Send size={17} aria-hidden="true" /> {busy ? `回答中 ${elapsed}s` : "发送"}
              </button>
            </div>
          </>}

          {!current && <div className="agent-chat-idle">
            <Sparkles size={40} aria-hidden="true" />
            <h2>{tab === "all" ? "先选一位伙伴" : "做一位属于你的智能体"}</h2>
            <p>{tab === "all"
              ? "左边列表里都是老师配好的智能体，点一个就能开始。"
              : "写好提示词，它只做你交代的那件事。平时也能边聊边改。"}</p>
            <button type="button" disabled={!signedIn} onClick={startCreate}>创建智能体</button>
            {status && <small role="status">{status}</small>}
          </div>}
        </>}
      </section>
    </div>
  </main>;
}
