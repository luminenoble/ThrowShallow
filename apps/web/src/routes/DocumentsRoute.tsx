import { useState } from 'react';
import { useParams } from 'react-router-dom';

import type { SourceAnchor } from '@/shared/api/types';
import { SourceViewer } from '@/shared/components';
import { DocumentsPanel } from '@/features/extraction/DocumentsPanel';

export function DocumentsRoute() {
  const { id = '' } = useParams();
  const [anchor, setAnchor] = useState<SourceAnchor | null>(null);
  return (
    <>
      <DocumentsPanel kbId={id} onSourceJump={setAnchor} />
      {anchor && (
        <SourceViewer
          docId={anchor.doc_id}
          page={anchor.page_no}
          bbox={anchor.bbox ?? null}
          onPageChange={(nextPage) =>
            setAnchor((current) =>
              current ? { ...current, page_no: nextPage, bbox: null } : current,
            )
          }
          onClose={() => setAnchor(null)}
        />
      )}
    </>
  );
}
