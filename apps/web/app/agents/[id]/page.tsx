import { redirect } from "next/navigation";

// 对话已经并进 /agents 的左列表右对话，这里只保留老链接的跳转，避免出现两套界面。
export default async function AgentChatRedirect({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  redirect(`/agents?agent=${encodeURIComponent(id)}`);
}
