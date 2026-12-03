"use client";

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";

import { AdminPageLayout, AdminSection } from "../components/admin-page-layout";
import { Tabs, useConfirm } from "../components/admin-ui-kit";
import { useTabFromQuery } from "../components/use-query-tab";
import { DataTable, type DataTableColumn } from "../components/data-table";
import { JobsPanel } from "../components/panels/jobs-panel";
import { OperationsPanel } from "../components/panels/operations-panel";
import { QuotasPanel } from "../components/panels/quotas-panel";
import { AvailableProviderModel, currentSession, deleteProvider, listAvailableProviderModels, listModelCalls, listProviders, ModelCallRecord, ProviderSummary, registerProvider, testProvider } from "../../../src/api-client";

type Capability = "text" | "image" | "video" | "music";
type ConfigurationMode = "preset" | "custom";
type ConnectionState = "idle" | "testing" | "success" | "verification_required" | "failure";
type ProviderDraft = { providerId: string; providerKind: string; modelId: string; apiKey: string; baseUrl: string; enabled: boolean; modelCatalog: string[] };
type ModelOption = { id: string; name: string };
type ProviderPreset = { group: string; label: string; providerKind: string; modelId: string; baseUrl: string; hint: string; catalog?: ModelOption[]; requiresEndpoint?: boolean };

const meta: Record<Capability, { label: string; shortLabel: string; icon: string; description: string; color: string }> = {
  text: { label: "文字模型", shortLabel: "文字", icon: "文", description: "对话、写作、网页 Vibe Coding 和智能体思考", color: "violet" },
  image: { label: "图片模型", shortLabel: "图片", icon: "图", description: "海报、插画、角色和视觉素材生成", color: "rose" },
  video: { label: "视频模型", shortLabel: "视频", icon: "影", description: "短视频、分镜和动态故事生成", color: "amber" },
  music: { label: "音乐模型", shortLabel: "音乐", icon: "音", description: "歌词、旋律、背景音乐与歌曲灵感生成", color: "cyan" },
};

const catalogs = {
  tokenHubText: ["hy4-preview", "hy3", "hunyuan-2.0-instruct", "hunyuan-2.0-thinking", "hunyuan-role", "deepseek-v4-pro-202606", "deepseek-v4-pro", "deepseek-v4-flash-202605"].map((id) => ({ id, name: id })),
  qwenText: ["qwen3.8-max", "qwen3.8-flash", "qwen3.7-max", "qwen3.7-plus", "qwen3.7-flash", "qwen3.6-plus", "qwen3.6-flash", "qwen3.5-plus", "qwen3.5-flash", "qwen-plus", "qwen-turbo"].map((id) => ({ id, name: id })),
  deepSeekText: ["deepseek-chat", "deepseek-reasoner", "deepseek-v3.2", "deepseek-v4-pro", "deepseek-v4-flash"].map((id) => ({ id, name: id })),
  zhipuText: ["glm-5.2", "glm-5.1", "glm-5", "glm-4-plus", "glm-4-flash", "glm-4-long"].map((id) => ({ id, name: id })),
  kimiText: ["kimi-k3", "kimi-k2.7-code", "kimi-k2.6", "kimi-k2.5", "moonshot-v1-8k", "moonshot-v1-32k", "moonshot-v1-128k"].map((id) => ({ id, name: id })),
  miniMaxText: ["MiniMax-M2.5", "MiniMax-M2.1", "MiniMax-Text-01"].map((id) => ({ id, name: id })),
  baiduText: ["ernie-4.5-turbo-128k", "ernie-4.5-turbo-vl-32k", "ernie-4.0-turbo-8k", "ernie-speed-128k"].map((id) => ({ id, name: id })),
  siliconFlowText: ["deepseek-ai/DeepSeek-V3", "deepseek-ai/DeepSeek-R1", "Qwen/Qwen3-32B", "Qwen/Qwen3-235B-A22B"].map((id) => ({ id, name: id })),
  ppioText: ["deepseek/deepseek-v3-0324", "deepseek/deepseek-r1", "qwen/qwen3-32b", "qwen/qwen2.5-72b-instruct"].map((id) => ({ id, name: id })),
  hunyuanText: ["hunyuan-turbos-latest", "hunyuan-large", "hunyuan-standard-256k", "hunyuan-vision"].map((id) => ({ id, name: id })),
  stepFunText: ["step-2-mini", "step-1-8k", "step-1-32k", "step-1-256k"].map((id) => ({ id, name: id })),
  sparkText: ["spark-x1", "spark-max", "spark-pro", "spark-lite"].map((id) => ({ id, name: id })),
  baichuanText: ["Baichuan4", "Baichuan3-Turbo", "Baichuan2-Turbo"].map((id) => ({ id, name: id })),
  yiText: ["yi-lightning", "yi-large", "yi-medium"].map((id) => ({ id, name: id })),
  senseNovaText: ["SenseChat-5", "SenseChat-Turbo", "SenseChat-Vision"].map((id) => ({ id, name: id })),
  mimoText: ["mimo-v2-flash", "mimo-v2-pro", "mimo-v1"].map((id) => ({ id, name: id })),
  qwenImage: ["qwen-image-3.0-pro", "qwen-image-3.0", "qwen-image-2.0-pro", "qwen-image-2.0", "wan2.7-image-pro", "wan2.7-image", "wan2.6-t2i", "wan2.6-image", "wan2.2-t2i-plus", "wan2.2-t2i-flash"].map((id) => ({ id, name: id })),
  qwenVideo: ["wan2.6-t2v", "wan2.6-i2v", "wan2.5-t2v-preview", "wan2.5-i2v-preview", "wan2.2-t2v-plus", "wan2.2-i2v-plus", "wanx2.1-t2v-plus"].map((id) => ({ id, name: id })),
  doubaoImage: ["doubao-seedream-5-0-pro-260628", "doubao-seedream-5-0-flash-260915", "doubao-seedream-5-0-260128", "doubao-seedream-4-5-251128", "doubao-seedream-4-0-20260415"].map((id) => ({ id, name: `${id}（需使用你的 Endpoint ID）` })),
  doubaoVideo: ["doubao-seedance-2-5-260628", "doubao-seedance-2-0-260128", "doubao-seedance-2-0-fast-260128", "doubao-seedance-2-0-mini-260615", "doubao-seedance-1-5-pro-251215"].map((id) => ({ id, name: `${id}（需使用你的 Endpoint ID）` })),
  qwenMusic: ["fun-music-v1", "fun-music-preview"].map((id) => ({ id, name: id })),
  doubaoMusic: ["doubao-seedmusic-1-0", "doubao-seedmusic-1-5-pro", "doubao-seedmusic-1-5-lite"].map((id) => ({ id, name: `${id}（需使用你的 Endpoint ID）` })),
  klingMusic: ["kling-music-v1", "kling-music-pro"].map((id) => ({ id, name: id })),
  miniMaxMusic: ["music-01", "music-02", "music-03"].map((id) => ({ id, name: id })),
};

const presets: Record<Capability, ProviderPreset[]> = {
  text: [
    { group: "国内模型平台", label: "火山方舟（豆包及第三方模型）", providerKind: "doubao", modelId: "doubao-seed-2-1-pro-260628", baseUrl: "https://ark.cn-beijing.volces.com/api/v3", hint: "已填入方舟地址和推荐文字模型；也可替换为你的 Endpoint ID。", catalog: [{ id: "doubao-seed-2-1-pro-260628", name: "doubao-seed-2-1-pro-260628" }, { id: "doubao-seed-2-1-lite-260628", name: "doubao-seed-2-1-lite-260628" }] },
    { group: "国内模型平台", label: "阿里云百炼（通义及第三方模型）", providerKind: "qwen", modelId: "qwen-plus", baseUrl: "https://dashscope.aliyuncs.com/compatible-mode/v1", hint: "已填入北京地域的 OpenAI 兼容地址和推荐模型，可在保存后刷新最新模型。", catalog: catalogs.qwenText },
    { group: "国内模型平台", label: "腾讯云 TokenHub", providerKind: "custom", modelId: "hy4-preview", baseUrl: "https://tokenhub.tencentmaas.com/v1", hint: "已填入中国大陆 OpenAI 兼容地址和混元推荐模型，可在保存后刷新可用模型。", catalog: catalogs.tokenHubText },
    { group: "国内模型平台", label: "百度智能云千帆 ModelBuilder", providerKind: "custom", modelId: "ernie-4.5-turbo-128k", baseUrl: "", hint: "内置千帆常用模型目录；兼容接口地址以你的千帆控制台为准。", catalog: catalogs.baiduText },
    { group: "国内模型平台", label: "硅基流动 SiliconFlow", providerKind: "custom", modelId: "deepseek-ai/DeepSeek-V3", baseUrl: "", hint: "内置硅基流动常用开源模型目录；Base URL 以控制台为准。", catalog: catalogs.siliconFlowText },
    { group: "国内模型平台", label: "PPIO 派欧云", providerKind: "custom", modelId: "deepseek/deepseek-v3-0324", baseUrl: "", hint: "内置 PPIO 常用模型目录；Base URL 以控制台为准。", catalog: catalogs.ppioText },
    { group: "国内自研模型", label: "深度求索 DeepSeek", providerKind: "deepseek", modelId: "deepseek-chat", baseUrl: "https://api.deepseek.com", hint: "适合对话、写作和网页 Vibe Coding；保存后可刷新服务商最新模型。", catalog: catalogs.deepSeekText },
    { group: "国内自研模型", label: "腾讯混元", providerKind: "custom", modelId: "hunyuan-turbos-latest", baseUrl: "https://api.hunyuan.cloud.tencent.com/v1", hint: "内置混元常用模型目录，实际可用模型取决于账号权限。", catalog: catalogs.hunyuanText },
    { group: "国内自研模型", label: "通义千问（直连百炼）", providerKind: "qwen", modelId: "qwen-plus", baseUrl: "https://dashscope.aliyuncs.com/compatible-mode/v1", hint: "已填入北京地域的 OpenAI 兼容地址和推荐模型。", catalog: catalogs.qwenText },
    { group: "国内自研模型", label: "智谱 AI GLM", providerKind: "zhipu", modelId: "glm-5.2", baseUrl: "https://open.bigmodel.cn/api/paas/v4", hint: "内置 GLM 常用模型目录，实际可用模型取决于你的账号权限。", catalog: catalogs.zhipuText },
    { group: "国内自研模型", label: "Kimi（月之暗面）", providerKind: "custom", modelId: "kimi-k3", baseUrl: "", hint: "内置 Kimi 常用模型目录；Base URL 以开放平台控制台为准。", catalog: catalogs.kimiText },
    { group: "国内自研模型", label: "MiniMax", providerKind: "custom", modelId: "MiniMax-M2.5", baseUrl: "", hint: "内置 MiniMax 常用模型目录；Base URL 以开放平台控制台为准。", catalog: catalogs.miniMaxText },
    { group: "国内自研模型", label: "阶跃星辰 StepFun", providerKind: "custom", modelId: "step-2-mini", baseUrl: "", hint: "内置阶跃星辰常用模型目录；Base URL 以开放平台控制台为准。", catalog: catalogs.stepFunText },
    { group: "国内自研模型", label: "讯飞星火", providerKind: "custom", modelId: "spark-x1", baseUrl: "", hint: "内置讯飞星火常用模型目录；HTTP 兼容地址以控制台为准。", catalog: catalogs.sparkText },
    { group: "国内自研模型", label: "百川智能", providerKind: "custom", modelId: "Baichuan4", baseUrl: "", hint: "内置百川常用模型目录；Base URL 以开放平台控制台为准。", catalog: catalogs.baichuanText },
    { group: "国内自研模型", label: "零一万物 Yi", providerKind: "custom", modelId: "yi-lightning", baseUrl: "", hint: "内置 Yi 常用模型目录；Base URL 以开放平台控制台为准。", catalog: catalogs.yiText },
    { group: "国内自研模型", label: "商汤日日新 SenseNova", providerKind: "custom", modelId: "SenseChat-5", baseUrl: "", hint: "内置商汤常用模型目录；Base URL 以开放平台控制台为准。", catalog: catalogs.senseNovaText },
    { group: "国内自研模型", label: "小米 MiMo", providerKind: "custom", modelId: "mimo-v2-flash", baseUrl: "", hint: "内置小米 MiMo 常用模型目录；Base URL 以开放平台控制台为准。", catalog: catalogs.mimoText },
  ],
  image: [
    { group: "国内模型平台", label: "火山方舟（豆包图像）", providerKind: "doubao", modelId: "doubao-seedream-4-0-20260415", baseUrl: "https://ark.cn-beijing.volces.com/api/v3", hint: "内置豆包图像模型目录；实际调用时请使用对应模型创建的 Endpoint ID。", catalog: catalogs.doubaoImage, requiresEndpoint: true },
    { group: "国内模型平台", label: "阿里云百炼（通义万相）", providerKind: "qwen", modelId: "qwen-image-3.0-pro", baseUrl: "https://dashscope.aliyuncs.com/api/v1", hint: "已填入百炼原生 API 地址和图像模型目录。", catalog: catalogs.qwenImage },
    { group: "国内模型平台", label: "腾讯云 TokenHub", providerKind: "custom", modelId: "", baseUrl: "", hint: "填写 TokenHub 控制台提供的图像模型接口配置。" },
    { group: "国内模型平台", label: "百度智能云千帆", providerKind: "custom", modelId: "", baseUrl: "", hint: "填写千帆控制台提供的图像模型接口配置。" },
    { group: "国内模型平台", label: "硅基流动 SiliconFlow", providerKind: "custom", modelId: "", baseUrl: "", hint: "填写硅基流动控制台提供的图像模型接口配置。" },
    { group: "国内自研模型", label: "腾讯混元图像", providerKind: "custom", modelId: "", baseUrl: "https://api.hunyuan.cloud.tencent.com/v1", hint: "填写已开通的混元图像模型名称。" },
    { group: "国内自研模型", label: "智谱 CogView", providerKind: "custom", modelId: "", baseUrl: "", hint: "填写智谱开放平台提供的图像模型接口配置。" },
    { group: "国内自研模型", label: "MiniMax 图像", providerKind: "custom", modelId: "", baseUrl: "", hint: "填写 MiniMax 开放平台提供的图像模型接口配置。" },
    { group: "国内自研模型", label: "阶跃星辰图像", providerKind: "custom", modelId: "", baseUrl: "", hint: "填写阶跃星辰开放平台提供的图像模型接口配置。" },
  ],
  video: [
    { group: "国内模型平台", label: "火山方舟（Seedance / 豆包视频）", providerKind: "doubao", modelId: "doubao-seedance-2-0-260128", baseUrl: "https://ark.cn-beijing.volces.com/api/v3", hint: "内置 Seedance 视频模型目录；实际调用时请使用对应模型创建的 Endpoint ID。", catalog: catalogs.doubaoVideo, requiresEndpoint: true },
    { group: "国内模型平台", label: "阿里云百炼（通义万相视频）", providerKind: "qwen", modelId: "wan2.6-t2v", baseUrl: "https://dashscope.aliyuncs.com/api/v1", hint: "已填入百炼原生 API 地址和视频模型目录。", catalog: catalogs.qwenVideo },
    { group: "国内模型平台", label: "腾讯云 TokenHub", providerKind: "custom", modelId: "", baseUrl: "", hint: "填写 TokenHub 控制台提供的视频模型接口配置。" },
    { group: "国内模型平台", label: "百度智能云千帆", providerKind: "custom", modelId: "", baseUrl: "", hint: "填写千帆控制台提供的视频模型接口配置。" },
    { group: "国内模型平台", label: "硅基流动 SiliconFlow", providerKind: "custom", modelId: "", baseUrl: "", hint: "填写硅基流动控制台提供的视频模型接口配置。" },
    { group: "国内自研模型", label: "腾讯混元视频", providerKind: "custom", modelId: "", baseUrl: "https://api.hunyuan.cloud.tencent.com/v1", hint: "填写已开通的混元视频模型名称。" },
    { group: "国内自研模型", label: "可灵 AI Kling", providerKind: "custom", modelId: "", baseUrl: "", hint: "填写可灵开放平台提供的视频模型接口配置。" },
    { group: "国内自研模型", label: "智谱 CogVideo", providerKind: "custom", modelId: "", baseUrl: "", hint: "填写智谱开放平台提供的视频模型接口配置。" },
    { group: "国内自研模型", label: "MiniMax 视频", providerKind: "custom", modelId: "", baseUrl: "", hint: "填写 MiniMax 开放平台提供的视频模型接口配置。" },
    { group: "国内自研模型", label: "阶跃星辰视频", providerKind: "custom", modelId: "", baseUrl: "", hint: "填写阶跃星辰开放平台提供的视频模型接口配置。" },
  ],
  music: [
    { group: "国内模型平台", label: "火山方舟（豆包音乐 / SeedMusic）", providerKind: "doubao", modelId: "doubao-seedmusic-1-0", baseUrl: "https://ark.cn-beijing.volces.com/api/v3", hint: "已填入方舟音乐接口地址和推荐模型；实际调用时请使用对应模型创建的 Endpoint ID。", catalog: catalogs.doubaoMusic, requiresEndpoint: true },
    { group: "国内模型平台", label: "阿里云百炼（通义万相音乐）", providerKind: "qwen", modelId: "fun-music-v1", baseUrl: "https://dashscope.aliyuncs.com/api/v1", hint: "Fun-Music 需先在百炼申请邀测开通；默认地址和模型可一键填入。", catalog: catalogs.qwenMusic },
    { group: "国内自研模型", label: "可灵 AI Kling 音乐", providerKind: "custom", modelId: "", baseUrl: "", hint: "填写可灵开放平台提供的音乐模型接口配置。", catalog: catalogs.klingMusic },
    { group: "国内自研模型", label: "MiniMax 海螺音乐", providerKind: "custom", modelId: "", baseUrl: "", hint: "填写 MiniMax 开放平台提供的音乐模型接口配置。", catalog: catalogs.miniMaxMusic },
    { group: "国内自研模型", label: "腾讯混元音乐", providerKind: "custom", modelId: "", baseUrl: "https://api.hunyuan.cloud.tencent.com/v1", hint: "填写已开通的混元音乐模型名称。" },
    { group: "国内自研模型", label: "智谱音乐", providerKind: "custom", modelId: "", baseUrl: "", hint: "填写智谱开放平台提供的音乐模型接口配置。" },
    { group: "国内自研模型", label: "阶跃星辰音乐", providerKind: "custom", modelId: "", baseUrl: "", hint: "填写阶跃星辰开放平台提供的音乐模型接口配置。" },
  ],
};

const emptyDraft = (capability: Capability, slot: number): ProviderDraft => ({ providerId: `${capability}-${slot}`, providerKind: "", modelId: "", apiKey: "", baseUrl: "", enabled: true, modelCatalog: [] });

/** 调用记录单批条数；接口上限 500，取 100 与后端默认一致。 */
const CALL_PAGE = 100;

/**
 * 调用记录的稳定标识。
 *
 * 表里没有主键，用这四个字段拼 —— 同一次调用能区分开，也够给 DataTable 当 rowKey。
 */
function callKey(call: ModelCallRecord): string {
  return `${call.created_at}-${call.provider_id}-${call.capability}-${call.outcome}`;
}
const draftForPreset = (capability: Capability, slot: number, presetIndex = 0): ProviderDraft => {
  const preset = presets[capability][presetIndex];
  return { ...emptyDraft(capability, slot), providerKind: preset.providerKind, modelId: preset.modelId, baseUrl: preset.baseUrl, modelCatalog: preset.modelId ? [preset.modelId] : [] };
};
const roleLabels = ["主模型", "备用模型", "兜底模型"];

export default function ProvidersAdminPage() {
  const [tab, setTab] = useState<"suppliers" | "quota" | "jobs" | "runtime">("suppliers");
  const confirm = useConfirm();
  useTabFromQuery<"suppliers" | "quota" | "jobs" | "runtime">(["suppliers", "quota", "jobs", "runtime"] as const, setTab, "suppliers");
  const [capability, setCapability] = useState<Capability>("text");
  const [selectedSlot, setSelectedSlot] = useState(0);
  const [mode, setMode] = useState<ConfigurationMode>("preset");
  const [selectedPreset, setSelectedPreset] = useState(0);
  const [providers, setProviders] = useState<ProviderSummary[]>([]);
  const [calls, setCalls] = useState<ModelCallRecord[]>([]);
  /** 调用记录一批取多少；上一批取满说明后面还有更早的。 */
  const [callsHasMore, setCallsHasMore] = useState(false);
  const [callsLoading, setCallsLoading] = useState(false);
  const [availableModels, setAvailableModels] = useState<AvailableProviderModel[]>([]);
  const [isDiscovering, setIsDiscovering] = useState(false);
  const [isQuickConfiguring, setIsQuickConfiguring] = useState(false);
  const [manualModelMode, setManualModelMode] = useState(false);
  const [connectionState, setConnectionState] = useState<ConnectionState>("idle");
  const [draft, setDraft] = useState<ProviderDraft>(emptyDraft("text", 1));
  const [status, setStatus] = useState("");
  const [listLoading, setListLoading] = useState(true);
  const [listError, setListError] = useState("");
  const activeProviders = useMemo(() => providers.filter((provider) => provider.capability === capability).sort((left, right) => left.priority - right.priority), [providers, capability]);
  const presetGroups = useMemo(() => presets[capability].reduce<Record<string, Array<{ preset: ProviderPreset; index: number }>>>((groups, preset, index) => {
    groups[preset.group] = [...(groups[preset.group] ?? []), { preset, index }];
    return groups;
  }, {}), [capability]);
  const chosen = activeProviders[selectedSlot];
  const activePreset = presets[capability][selectedPreset] ?? presets[capability][0];
  const usesRecommendedModel = Boolean(activePreset.modelId && draft.modelId === activePreset.modelId);
  const modelOptions = useMemo(() => {
    const options = [
      ...(activePreset.catalog ?? []),
      ...(activePreset.modelId ? [{ id: activePreset.modelId, name: `推荐模型 · ${activePreset.modelId}` }] : []),
      ...draft.modelCatalog.map((id) => ({ id, name: `已保存模型 · ${id}` })),
      ...availableModels,
      ...(draft.modelId && draft.modelId !== activePreset.modelId && !availableModels.some((model) => model.id === draft.modelId) ? [{ id: draft.modelId, name: `当前配置 · ${draft.modelId}` }] : []),
    ];
    return Array.from(new Map(options.map((model) => [model.id, model])).values());
  }, [activePreset.catalog, activePreset.modelId, availableModels, draft.modelCatalog, draft.modelId]);
  const configuredCount = (kind: Capability) => providers.filter((provider) => provider.capability === kind && provider.enabled).length;
  const callStats = useMemo(() => { const total = calls.length; const succeeded = calls.filter((call) => call.outcome === "succeeded").length; return { total, succeeded, failed: total - succeeded, successRate: total ? Math.round((succeeded / total) * 100) : 0 }; }, [calls]);

  const refresh = async () => {
    const session = currentSession();
    if (!session) return;
    const [nextProviders, nextCalls] = await Promise.all([listProviders(session.accessToken), listModelCalls(session.accessToken, { limit: CALL_PAGE })]);
    setProviders(nextProviders);
    setCalls(nextCalls);
    setCallsHasMore(nextCalls.length >= CALL_PAGE);
  };

  /**
   * 往后取更多调用记录。
   *
   * 调用表一直在写，offset 会随新记录漂移，所以按关键字段去重 ——
   * 既避免重复行，也避免 DataTable 的 rowKey 撞车。
   */
  const loadMoreCalls = async () => {
    const session = currentSession();
    if (!session || callsLoading) return;
    setCallsLoading(true);
    try {
      const batch = await listModelCalls(session.accessToken, { offset: calls.length, limit: CALL_PAGE });
      setCalls((current) => {
        const seen = new Set(current.map(callKey));
        return [...current, ...batch.filter((call) => !seen.has(callKey(call)))];
      });
      setCallsHasMore(batch.length >= CALL_PAGE);
    } catch {
      setListError("读取更多调用记录失败，请稍后重试。");
    } finally {
      setCallsLoading(false);
    }
  };

  const loadList = async () => {
    setListLoading(true);
    setListError("");
    try {
      await refresh();
      setListLoading(false);
    } catch (error) {
      setListLoading(false);
      setListError(error instanceof Error ? error.message : "暂时无法读取服务端配置或调用记录。");
    }
  };

  useEffect(() => { void loadList(); }, []);
  useEffect(() => {
    const provider = activeProviders[selectedSlot];
    setDraft(provider ? { providerId: provider.provider_id, providerKind: provider.provider_kind, modelId: provider.model_id, apiKey: "", baseUrl: provider.base_url, enabled: provider.enabled, modelCatalog: provider.model_catalog ?? [] } : draftForPreset(capability, selectedSlot + 1));
    const matchingPresetIndex = provider ? presets[capability].findIndex((preset) => preset.providerKind === provider.provider_kind && preset.baseUrl === provider.base_url) : 0;
    setSelectedPreset(matchingPresetIndex >= 0 ? matchingPresetIndex : 0);
    setAvailableModels([]);
    setConnectionState("idle");
    setMode(provider?.provider_kind === "custom" ? "custom" : "preset");
    setManualModelMode(false);
  }, [capability, selectedSlot, providers]);

  function chooseCapability(next: Capability) { setCapability(next); setSelectedSlot(0); setStatus(""); }
  function updateDraft(next: Partial<ProviderDraft>) {
    setDraft((current) => ({ ...current, ...next }));
    setConnectionState("idle");
  }
  function applyPreset(index: number) {
    const preset = presets[capability][index];
    setSelectedPreset(index);
    setManualModelMode(false);
    updateDraft({ providerKind: preset.providerKind, modelId: preset.modelId, baseUrl: preset.baseUrl, modelCatalog: preset.modelId ? [preset.modelId] : [] });
    setStatus(`已填入 ${preset.label} 的服务商类型、推荐模型和 Base URL；只需补充 API Key。`);
  }
  function applyRecommendedModel() {
    if (!activePreset.modelId) return setStatus("该服务商需要在控制台创建 Endpoint ID，请将 Endpoint ID 粘贴到模型名称栏。");
    if (draft.modelId === activePreset.modelId) return setStatus(`当前已使用推荐模型：${activePreset.modelId}。`);
    setManualModelMode(false);
    updateDraft({ modelId: activePreset.modelId });
    setStatus(`已一键填入推荐模型：${activePreset.modelId}。`);
  }
  function addManualModel() {
    const modelId = draft.modelId.trim();
    if (!modelId) return setStatus(activePreset.requiresEndpoint ? "请先粘贴 Endpoint ID。" : "请先输入模型名称。");
    updateDraft({ modelCatalog: Array.from(new Set([...draft.modelCatalog, modelId])) });
    setManualModelMode(false);
    setStatus(`已加入下拉列表：${modelId}。点击“确认配置”后会永久保存。`);
  }
  async function refreshAvailableModels() {
    const session = currentSession();
    if (!session || !chosen) return setStatus("请先保存该 API 配置，再刷新服务商的最新模型列表。");
    setIsDiscovering(true);
    try {
      const models = await listAvailableProviderModels(session.accessToken, chosen.provider_id);
      const modelCatalog = Array.from(new Set([...draft.modelCatalog, ...models.map((model) => model.id)]));
      await registerProvider(session.accessToken, { providerId: draft.providerId, capability, region: "domestic", providerKind: draft.providerKind, modelId: draft.modelId, baseUrl: draft.baseUrl, priority: selectedSlot + 1, enabled: draft.enabled, modelCatalog });
      setAvailableModels(models);
      setDraft((current) => ({ ...current, modelCatalog }));
      await refresh();
      setStatus(`已一键更新并保存 ${models.length} 个服务商模型；打开下拉即可选择。`);
    } catch (error) { setStatus(error instanceof Error ? error.message : "刷新模型列表失败。"); }
    finally { setIsDiscovering(false); }
  }
  async function persistProvider(): Promise<string> {
    const session = currentSession();
    if (!session) throw new Error("请先使用平台管理员账号登录。");
    if (!draft.providerId.trim() || !draft.modelId.trim() || !draft.baseUrl.trim() || (!draft.apiKey.trim() && !chosen?.api_key)) throw new Error("请填写模型名称和 Base URL；首次保存还需要 API Key。");
    const providerId = draft.providerId.trim();
    await registerProvider(session.accessToken, { providerId, capability, region: "domestic", ...(draft.apiKey.trim() ? { apiKey: draft.apiKey.trim() } : {}), providerKind: draft.providerKind.trim() || "custom", modelId: draft.modelId.trim(), baseUrl: draft.baseUrl.trim(), priority: selectedSlot + 1, enabled: draft.enabled, modelCatalog: Array.from(new Set([...draft.modelCatalog, draft.modelId.trim()])).filter(Boolean) });
    setDraft((value) => ({ ...value, apiKey: "" }));
    await refresh();
    return providerId;
  }
  async function save() {
    try {
      await persistProvider();
      setConnectionState("idle");
      setStatus(`${roleLabels[selectedSlot]}已加密保存，会按“主用 → 备用 → 兜底”顺序自动降级。`);
    } catch (error) { setStatus(error instanceof Error ? error.message : "保存失败。"); }
  }
  async function quickConfigure() {
    const session = currentSession();
    if (!session) return setStatus("请先使用平台管理员账号登录。");
    setIsQuickConfiguring(true);
    setConnectionState("testing");
    setStatus("正在保存配置并发起最小连通测试…");
    try {
      const providerId = await persistProvider();
      const result = await testProvider(session.accessToken, providerId);
      setConnectionState(result.status === "connected" ? "success" : "verification_required");
      setStatus(result.message || "配置已保存，请进行一次实际生成验证。 ");
    } catch (error) {
      setConnectionState("failure");
      setStatus(error instanceof Error ? error.message : "保存或连接测试失败。");
    } finally { setIsQuickConfiguring(false); }
  }
  function remove() {
    const session = currentSession();
    if (!session || !chosen) return setStatus("当前调度位还没有已保存的配置。");
    const target = chosen;
    // 删除会连带清掉密钥与调度位，误点一次就得重新填整份配置，先确认。
    confirm.ask({
      title: `删除「${target.model_id || target.provider_id}」的配置？`,
      description: "该模型会从自动调用队列移除，密钥一并清除。正在使用它的生成任务会失败，需要重新配置后才能继续。",
      confirmText: "删除配置",
      destructive: true,
      run: async () => {
        try {
          await deleteProvider(session.accessToken, target.provider_id);
          await refresh();
          setStatus("该模型已从自动调用队列移除。");
        } catch { setStatus("删除失败。"); }
      },
    });
  }
  async function testConnection() {
    const session = currentSession();
    if (!session || !chosen) return setStatus("请先保存该模型配置。");
    setConnectionState("testing");
    setStatus("正在向服务商发起安全连通测试…");
    try {
      const result = await testProvider(session.accessToken, chosen.provider_id);
      setConnectionState(result.status === "connected" ? "success" : result.status === "verification_required" ? "verification_required" : "failure");
      setStatus(result.message || "连接测试未通过，请检查当前配置。");
    } catch (error) {
      setConnectionState("failure");
      setStatus(error instanceof Error ? error.message : "连接测试失败，请检查 API Key、模型名称和接口地址后再试。");
    }
  }

  const callColumns: Array<DataTableColumn<ModelCallRecord>> = [
    { key: "time", header: "时间", size: "minmax(0,1.5fr)", render: (call) => new Date(call.created_at).toLocaleString("zh-CN", { hour12: false }) },
    { key: "capability", header: "能力", size: "minmax(0,.8fr)", render: (call) => call.capability },
    { key: "provider", header: "API 配置", size: "minmax(0,1.4fr)", render: (call) => <span style={{ fontFamily: "var(--adm-mono)", fontSize: 12 }}>{call.provider_id}</span> },
    {
      key: "outcome",
      header: "结果",
      size: "minmax(0,.8fr)",
      render: (call) => (
        <span className={`status-chip ${call.outcome === "succeeded" ? "status-chip--good" : "status-chip--warn"}`}>
          {call.outcome === "succeeded" ? "成功" : call.outcome}
        </span>
      ),
    },
    { key: "org", header: "机构", size: "minmax(0,1fr)", render: (call) => call.organization_id },
  ];
  const feedbackClass = connectionState === "success"
    ? "admin-feedback admin-feedback--success"
    : connectionState === "verification_required"
      ? "admin-feedback admin-feedback--warn"
      : connectionState === "failure"
        ? "admin-feedback admin-feedback--danger"
        : "admin-feedback";

  return <>
    <AdminPageLayout
      eyebrow="AI CAPABILITY CENTER"
      title="AI 能力中心"
      description="按能力配置模型与调用顺序，并统一查看额度、生成任务和运行时状态。"
      actions={<a className="admin-secondary-button" href="#model-call-log">查看调用记录</a>}
    >
      <Tabs<"suppliers" | "quota" | "jobs" | "runtime"> variant="nav"
        tabs={[
          { value: "suppliers", label: "供应商与模型" },
          { value: "quota", label: "额度与积分" },
          { value: "jobs", label: "生成任务" },
          { value: "runtime", label: "系统运行时" },
        ]}
        value={tab}
        onChange={setTab}
      />

      {tab === "quota" && <div className="admin-embedded"><QuotasPanel /></div>}
      {tab === "jobs" && <div className="admin-embedded"><JobsPanel /></div>}
      {tab === "runtime" && <div className="admin-embedded"><OperationsPanel /></div>}

      {tab === "suppliers" && <>
        <AdminSection title="能力总览" description="每项能力最多 3 个模型，主用不可用时自动切到下一个。点击卡片切换下面的配置。">
          <div className="admin-capability-grid">
            {(Object.keys(meta) as Capability[]).map((item) => {
              const list = providers.filter((provider) => provider.capability === item).sort((left, right) => left.priority - right.priority);
              const primary = list[0];
              const enabledCount = configuredCount(item);
              return <button
                type="button"
                key={item}
                className={`admin-capability ${capability === item ? "is-active" : ""}`}
                onClick={() => chooseCapability(item)}
                aria-pressed={capability === item}
              >
                <span className="admin-capability__icon" aria-hidden="true">{meta[item].icon}</span>
                <span className="admin-capability__body">
                  <b>{meta[item].label}</b>
                  <small>{primary ? primary.model_id : "尚未配置"}</small>
                  <em>{primary ? primary.provider_kind : "未选择服务商"}</em>
                </span>
                <span className={`status-chip admin-capability__count ${enabledCount ? "status-chip--good" : "status-chip--warn"}`}>
                  {enabledCount ? `${enabledCount} / 3 已启用` : "待配置"}
                </span>
              </button>;
            })}
          </div>
        </AdminSection>

        <AdminSection
          title={`${meta[capability].label} · 调用顺序与配置`}
          description={meta[capability].description}
          toolbar={<span className={`status-chip ${activeProviders.length ? "status-chip--good" : "status-chip--warn"}`}>{activeProviders.length ? `${activeProviders.length} 个模型在队列` : "尚未配置"}</span>}
        >
          <div className="admin-split admin-split--aside-left">
            <div className="admin-slot-list">
              {[0, 1, 2].map((slot) => {
                const provider = activeProviders[slot];
                return <button
                  type="button"
                  key={slot}
                  className={`admin-slot ${selectedSlot === slot ? "is-selected" : ""}`}
                  onClick={() => setSelectedSlot(slot)}
                  aria-pressed={selectedSlot === slot}
                >
                  <span className="admin-slot__index">{slot + 1}</span>
                  <span className="admin-slot__body">
                    <b>{roleLabels[slot]}</b>
                    <span>{provider ? `${provider.provider_kind} · ${provider.model_id}` : "尚未配置"}</span>
                  </span>
                  <span className={`status-chip ${provider?.enabled ? "status-chip--good" : ""}`}>{provider?.enabled ? "启用" : provider ? "停用" : "空"}</span>
                </button>;
              })}
              <div className="admin-route-note">
                <b>自动降级规则</b>
                <p>{activeProviders.length ? `当前顺序：${activeProviders.map((provider, index) => `${index + 1}. ${provider.provider_kind}`).join(" → ")}` : "从主模型开始添加，最多配置 3 个。"}</p>
              </div>
            </div>

            <div className="admin-form-panel">
              <header className="admin-form-panel__head">
                <div>
                  <b>{chosen ? chosen.provider_kind : `添加${roleLabels[selectedSlot]}`}</b>
                  <small>配置 {selectedSlot + 1} · {roleLabels[selectedSlot]}{chosen ? ` · ${chosen.model_id}` : ""}</small>
                </div>
                <span className={`status-chip ${draft.enabled ? "status-chip--good" : ""}`}>{draft.enabled ? "已启用" : "已停用"}</span>
              </header>

              <Tabs<ConfigurationMode>
                tabs={[{ value: "preset", label: "服务商预设" }, { value: "custom", label: "自定义 API" }]}
                value={mode}
                onChange={setMode}
              />

              {mode === "preset" && <div className="admin-preset">
                <label className="admin-field">模型服务商
                  <select value={selectedPreset} onChange={(event) => applyPreset(Number(event.target.value))}>
                    {Object.entries(presetGroups).map(([group, options]) => <optgroup label={group} key={group}>{options.map(({ preset, index }) => <option value={index} key={preset.label}>{preset.label}</option>)}</optgroup>)}
                  </select>
                </label>
                <p>{activePreset.hint}</p>
                <div className="admin-drawer__row">
                  <button className="admin-secondary-button" type="button" onClick={() => applyPreset(selectedPreset)}>一键填充类型、模型和 Base URL</button>
                  {usesRecommendedModel && <span className="status-chip status-chip--good">已使用推荐模型</span>}
                </div>
              </div>}

              <div className="admin-field-grid">
                {mode === "custom" && <label className="admin-field">配置标识
                  <input value={draft.providerId} onChange={(event) => updateDraft({ providerId: event.target.value })} placeholder="例如 text-custom-1" />
                </label>}
                <label className={`admin-field ${mode === "preset" ? "admin-field--wide" : ""}`}>服务商类型
                  <input value={draft.providerKind} onChange={(event) => updateDraft({ providerKind: event.target.value })} placeholder="deepseek / doubao / qwen / custom" />
                </label>
                <label className="admin-field admin-field--wide">
                  {activePreset.requiresEndpoint ? "Endpoint ID" : "模型名称"}
                  <span className="admin-field__hint">{activePreset.requiresEndpoint
                    ? <>从火山方舟控制台的接入点页面复制 Endpoint ID · <a className="admin-field__hint" href="https://console.volcengine.com/ark/region%3Acn-beijing/endpoint?config=%7B%7D" target="_blank" rel="noreferrer">打开接入点管理 ↗</a></>
                    : "选择已有模型，或手动添加服务商提供的模型名称"}</span>
                  <div className="admin-field-row">
                    <select
                      value={manualModelMode ? "__manual__" : draft.modelId}
                      onChange={(event) => {
                        if (event.target.value === "__manual__") { setManualModelMode(true); return; }
                        setManualModelMode(false);
                        updateDraft({ modelId: event.target.value });
                      }}
                    >
                      <option value="" disabled>请选择模型</option>
                      {modelOptions.length > 0 && <optgroup label="内置 / 已保存模型">{modelOptions.map((model) => <option value={model.id} key={model.id}>{model.name}</option>)}</optgroup>}
                      <option value="__manual__">{activePreset.requiresEndpoint ? "手动填写 Endpoint ID" : "手动添加模型名称"}</option>
                    </select>
                    <button className="admin-secondary-button" type="button" disabled={!chosen || isDiscovering} onClick={() => void refreshAvailableModels()}>{isDiscovering ? "更新中…" : "更新模型列表"}</button>
                  </div>
                  {manualModelMode && <div className="admin-field-row">
                    <input value={draft.modelId} onChange={(event) => updateDraft({ modelId: event.target.value })} placeholder={activePreset.requiresEndpoint ? "例如 ep-2026xxxx" : "请输入服务商提供的模型名称"} />
                    <button className="admin-secondary-button" type="button" onClick={addManualModel}>加入列表</button>
                  </div>}
                </label>
                <label className="admin-field admin-field--wide">API Key
                  <span className="admin-field__hint">仅加密保存，保存后不会再显示</span>
                  <input type="password" value={draft.apiKey} onChange={(event) => updateDraft({ apiKey: event.target.value })} placeholder={chosen?.api_key || "请输入 API Key"} autoComplete="new-password" />
                </label>
                <label className="admin-field admin-field--wide">Base URL
                  <input value={draft.baseUrl} placeholder="服务商 API 地址" onChange={(event) => updateDraft({ baseUrl: event.target.value })} />
                </label>
              </div>

              <label className="admin-checkbox-row">
                <input type="checkbox" checked={draft.enabled} onChange={(event) => updateDraft({ enabled: event.target.checked })} />
                <span>启用此模型</span>
              </label>

              <div className="admin-form-actions">
                <button className={`admin-secondary-button ${connectionState === "success" ? "is-success" : connectionState === "verification_required" ? "is-warning" : ""}`} type="button" disabled={!chosen || connectionState === "testing"} onClick={() => void testConnection()}>{connectionState === "testing" ? "连接测试中…" : connectionState === "success" ? "✓ 测试成功" : connectionState === "verification_required" ? "需实际生成验证" : "检测模型状态"}</button>
                <button className="admin-secondary-button is-danger" type="button" disabled={!chosen} onClick={() => void remove()}>删除</button>
                <button className="admin-secondary-button" type="button" disabled={isQuickConfiguring} onClick={() => void quickConfigure()}>{isQuickConfiguring ? "配置测试中…" : "保存并测试"}</button>
                <button className="admin-primary-button" type="button" onClick={() => void save()}>确认配置</button>
              </div>

              {status && <div className={feedbackClass} role={connectionState === "failure" ? "alert" : "status"}>{status}</div>}
              <p className="admin-field__hint">安全说明：学生与老师不会接触 API Key，密钥只以加密形式保存在服务端。</p>
            </div>
          </div>
        </AdminSection>

        <div id="model-call-log">
          <AdminSection
            title="最近调用与自动切换"
            description="真实调用记录，用于定位异常、额度用尽和降级情况。"
            toolbar={<div className="admin-stat-inline">
              <span>调用 <b>{callStats.total}</b></span>
              <span>成功率 <b>{callStats.total ? `${callStats.successRate}%` : "—"}</b></span>
              <span>失败 <b className={callStats.failed ? "is-warning" : ""}>{callStats.failed}</b></span>
              <Link className="admin-button--quiet" href="/admin/providers?tab=quota">查看额度</Link>
            </div>}
          >
            {listError && <div className="admin-feedback admin-feedback--danger" role="alert" style={{ marginBottom: 10 }}>读取失败：{listError} <button className="admin-secondary-button" type="button" style={{ marginLeft: 8, height: 26 }} onClick={() => void loadList()}>重试</button></div>}
            <DataTable
              rows={calls}
              columns={callColumns}
              rowKey={callKey}
              loading={listLoading}
              loadingText="正在读取调用记录…"
              pageSize={20}
              empty={<><strong>暂无真实调用记录</strong><span>配置供应商并产生调用后会在这里出现。</span></>}
              rowActionsLabel="模型调用记录"
            />
            {callsHasMore && (
              <div className="admin-inline-actions" style={{ marginTop: 10 }}>
                <button className="admin-secondary-button" type="button" disabled={callsLoading} onClick={() => void loadMoreCalls()}>
                  {callsLoading ? "读取中…" : "加载更早的调用"}
                </button>
                <small style={{ color: "var(--adm-label-2)" }}>已加载最近 {calls.length} 条，上面的成功率也只按这批算。</small>
              </div>
            )}
          </AdminSection>
        </div>
      </>}
    </AdminPageLayout>
      {confirm.node}
    </>;
}
