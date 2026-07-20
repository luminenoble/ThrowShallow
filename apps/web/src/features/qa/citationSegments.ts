import type { Citation } from '@/shared/api/types';

export type CitationSegment =
  | { type: 'text'; value: string; key: string }
  | { type: 'citation'; citation: Citation; index: number; key: string };

const CITATION_RE = /\[node:([0-9a-fA-F-]+)\]/g;

export function parseCitationSegments(content: string, citations: Citation[]): CitationSegment[] {
  const segments: CitationSegment[] = [];
  const citationByNode = new Map(citations.map((citation) => [citation.node_id, citation]));
  const numberByNode = new Map<string, number>();
  let nextNumber = 1;
  let last = 0;
  let match: RegExpExecArray | null;
  CITATION_RE.lastIndex = 0;

  while ((match = CITATION_RE.exec(content))) {
    if (match.index > last) {
      segments.push({
        type: 'text',
        value: content.slice(last, match.index),
        key: `text-${last}`,
      });
    }
    const nodeId = match[1];
    let index = numberByNode.get(nodeId);
    if (!index) {
      index = nextNumber++;
      numberByNode.set(nodeId, index);
    }
    segments.push({
      type: 'citation',
      citation: citationByNode.get(nodeId) ?? { node_id: nodeId, anchors: [] },
      index,
      key: `citation-${match.index}`,
    });
    last = match.index + match[0].length;
  }

  if (last < content.length || segments.length === 0) {
    segments.push({ type: 'text', value: content.slice(last), key: `text-${last}` });
  }
  return segments;
}
