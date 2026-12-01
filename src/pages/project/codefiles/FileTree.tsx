import { useMemo, useState } from "react";
import type { SourceFileNode } from "@/api/types";
import { Input } from "@/components/ui";

interface Props {
  files: SourceFileNode[];
  selected: string;
  onSelect: (path: string) => void;
}

/** 文件树：按目录分组、可筛选；测试文件标绿、末尾数字为方法数。 */
export function FileTree({ files, selected, onSelect }: Props) {
  const [query, setQuery] = useState("");

  const groups = useMemo(() => {
    const filtered = query
      ? files.filter((f) => f.path.toLowerCase().includes(query.toLowerCase()))
      : files;
    const map = new Map<string, SourceFileNode[]>();
    for (const file of filtered) {
      const dir = file.dir || ".";
      map.set(dir, [...(map.get(dir) ?? []), file]);
    }
    return Array.from(map.entries()).sort((a, b) => a[0].localeCompare(b[0]));
  }, [files, query]);

  return (
    <div className="flex h-full flex-col">
      <Input className="mb-2 w-full" placeholder="筛选文件路径" value={query} onChange={(e) => setQuery(e.target.value)} />
      <div className="flex-1 overflow-y-auto pr-1">
        {groups.map(([dir, items]) => (
          <div key={dir} className="mb-2">
            <div className="mb-1 truncate font-mono text-[10px] text-ink-400" title={dir}>{dir}/</div>
            {items.map((file) => (
              <button
                key={file.path}
                onClick={() => onSelect(file.path)}
                title={file.path}
                className={`flex w-full items-center gap-1.5 rounded px-2 py-1 text-left text-[11px] transition-colors ${
                  selected === file.path ? "bg-brand-50 text-brand-700" : "text-ink-600 hover:bg-ink-50"
                }`}
              >
                <span className={`truncate ${file.isTest ? "text-emerald-600" : ""}`}>{file.name}</span>
                {file.methods > 0 && <span className="ml-auto text-[10px] text-ink-400">{file.methods}</span>}
                {file.isTest && <span className="text-[9px] text-emerald-500">测试</span>}
              </button>
            ))}
          </div>
        ))}
        {groups.length === 0 && <div className="py-6 text-center text-[11px] text-ink-400">没有匹配的文件</div>}
      </div>
    </div>
  );
}