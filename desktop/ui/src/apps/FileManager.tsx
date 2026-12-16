import React, { useEffect, useState } from "react";
import { FileText, Folder, FolderPlus, Grid, List, Search, Sparkles, CopyCheck } from "lucide-react";
import { api } from "../api/client";

interface FileItem {
  name: string;
  path: string;
  is_dir: boolean;
  size_bytes: number;
  category: string;
}

export const FileManager: React.FC = () => {
  const [path, setPath] = useState<string>("");
  const [roots, setRoots] = useState<string[]>([]);
  const [items, setItems] = useState<FileItem[]>([]);
  const [grid, setGrid] = useState(false);
  const [search, setSearch] = useState("");
  const [preview, setPreview] = useState<string>("");
  const [statusMsg, setStatusMsg] = useState<string>("");

  const load = async (targetPath?: string) => {
    try {
      const res = await api.listFiles(targetPath);
      setPath(res.path);
      setRoots(res.roots);
      setItems(res.items);
      setStatusMsg(`${res.items.length} items in ${res.path}`);
    } catch (e) {
      setStatusMsg(String(e));
    }
  };

  useEffect(() => { load(); }, []);

  const runSearch = async () => {
    if (!search.trim()) { load(path); return; }
    const res = await api.brokerExecute("fs.search", { query: search, path, search_content: true });
    const matches = (res.data.matches as FileItem[]) || [];
    setItems(matches);
    setStatusMsg(`Found ${matches.length} search match(es)`);
  };

  const inspectFile = async (item: FileItem) => {
    if (item.is_dir) { load(item.path); return; }
    const res = await api.brokerExecute("fs.read_preview", { path: item.path });
    setPreview((res.data.preview as string) || `${item.name} (${item.size_bytes} bytes, ${item.category})`);
  };

  const createSampleFolder = async () => {
    const name = `AION_Folder_${Math.floor(Math.random() * 900 + 100)}`;
    await api.brokerExecute("fs.mkdir", { path: `${path}/${name}` });
    load(path);
  };

  const findDuplicates = async () => {
    const res = await api.brokerExecute("fs.duplicates", { path });
    setStatusMsg(`Duplicate groups in folder: ${res.data.group_count ?? 0}`);
  };

  const planOrganize = async () => {
    const res = await api.brokerExecute("fs.organize_plan", { path });
    setStatusMsg(`Organize preview: ${res.data.move_count ?? 0} file(s) ready to categorize.`);
  };

  return (
    <div style={{ display: "grid", gridTemplateColumns: "180px 1fr", gap: 14, height: "100%" }}>
      <div className="card" style={{ display: "flex", flexDirection: "column", gap: 6 }}>
        <div className="muted" style={{ fontWeight: 600, marginBottom: 4 }}>Permitted Roots</div>
        {roots.map((r) => (
          <button
            key={r}
            className="btn"
            style={{ justifyContent: "flex-start", fontSize: 12, background: path === r ? "var(--accent-soft)" : undefined }}
            onClick={() => load(r)}
          >
            <Folder size={14} /> {r.split("/").pop() || r}
          </button>
        ))}
      </div>

      <div style={{ display: "flex", flexDirection: "column", gap: 10, minWidth: 0 }}>
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
          <input
            className="input"
            style={{ flex: 1, minWidth: 180 }}
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && runSearch()}
            placeholder="Natural / content search inside permitted folders..."
          />
          <button className="btn" onClick={runSearch}><Search size={14} /> Search</button>
          <button className="btn" onClick={createSampleFolder}><FolderPlus size={14} /> New Folder</button>
          <button className="btn" onClick={findDuplicates}><CopyCheck size={14} /> Duplicates</button>
          <button className="btn" onClick={planOrganize}><Sparkles size={14} /> Organize Plan</button>
          <button className="btn" onClick={() => setGrid((g) => !g)}>{grid ? <List size={14} /> : <Grid size={14} />}</button>
        </div>

        <div className="muted">{statusMsg}</div>

        <div style={{ flex: 1, overflow: "auto", display: grid ? "grid" : "flex", gridTemplateColumns: "repeat(auto-fill, minmax(140px, 1fr))", flexDirection: "column", gap: 6 }}>
          {items.map((it) => (
            <button
              key={it.path}
              className="btn"
              style={{ justifyContent: "space-between", padding: "8px 10px" }}
              onClick={() => inspectFile(it)}
            >
              <span style={{ display: "flex", alignItems: "center", gap: 8, overflow: "hidden", textOverflow: "ellipsis" }}>
                {it.is_dir ? <Folder size={15} color="#60a5fa" /> : <FileText size={15} />}
                <span style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{it.name}</span>
              </span>
              <span className="muted">{it.is_dir ? "Dir" : `${Math.max(1, Math.round(it.size_bytes / 1024))} KB`}</span>
            </button>
          ))}
        </div>

        {preview && (
          <pre className="card mono" style={{ maxHeight: 110, overflow: "auto", fontSize: 11 }}>
            {preview}
          </pre>
        )}
      </div>
    </div>
  );
};
