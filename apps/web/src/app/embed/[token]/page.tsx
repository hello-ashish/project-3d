import { SharedViewerCanvas } from "@/components/viewport/SharedViewerCanvas";

export default async function EmbedProjectPage({
  params,
}: {
  params: Promise<{ token: string }>;
}) {
  const { token } = await params;
  return <SharedViewerCanvas token={token} embedMode />;
}
