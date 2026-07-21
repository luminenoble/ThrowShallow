import { useState } from 'react';
import { useParams } from 'react-router-dom';

import type { SourceAnchor } from '@/shared/api/types';
import { SourceViewer } from '@/shared/components';
import { QaPanel } from '@/features/qa/QaPanel';

export function QaRoute() {
  const { id = '' } = useParams();
  const [anchor, setAnchor] = useState<SourceAnchor | null>(null);
  return (
    <div style={{ maxWidth: 820, margin: '0 auto', height: 'calc(100vh - 64px)' }}>
      <QaPanel kbId={id} onCitationClick={(_nid, a) => a && setAnchor(a)} />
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
    </div>
  );
}
