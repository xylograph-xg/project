// Run in cua_repl with the browser's native app binding and the verified, resolved prompt path.
async function selectFavoriteAttachment(app, promptPath) {
  const parts = promptPath.split("/");
  const folder = "待发给 Gemini";
  if (!promptPath.startsWith("/") || parts.includes("..") || parts.at(-2) !== folder ||
      !parts.at(-1).endsWith(".md")) {
    throw new Error("需要本轮待发 Markdown 的实际绝对路径");
  }

  async function pickerLines() {
    const state = await app.getAXState({ disableDiffing: true, emit: false });
    if (!state.includes("ID: open-panel")) throw new Error("未找到系统打开文件窗口");
    return state.split("\n");
  }

  function uniqueIndex(lines) {
    if (lines.length !== 1) return null;
    const match = lines[0].trimStart().match(/^(\d+)\s/);
    return match ? Number(match[1]) : null;
  }

  const sidebar = uniqueIndex((await pickerLines()).filter(line =>
    /\brow\b/.test(line) && /(?:Value: |Description: |\) )待发给 Gemini(?:,|$)/.test(line)
  ));
  if (sidebar === null) return "侧边栏未找到唯一收藏，请使用完整路径选档";
  await app.click(sidebar);

  const file = uniqueIndex((await pickerLines()).filter(line => {
    const url = line.match(/\bURL: file:\/\/([^,\s]+)/);
    if (!url) return false;
    try { return decodeURIComponent(url[1]) === promptPath; }
    catch { return false; }
  }));
  if (file === null) return "当前视图未显示唯一匹配的文件，请使用完整路径选档";
  await app.click(file, { clickCount: 2 });
  return "已选择文件，请核对网页附件预览";
}
