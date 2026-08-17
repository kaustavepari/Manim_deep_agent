import { createPortal } from 'react-dom';

// A self-rendered confirm dialog, standing in for window.confirm(). Some
// embedded browser views (e.g. VS Code's built-in preview) never show native
// confirm()/alert() dialogs at all — the call just resolves falsy with no UI,
// which silently no-ops anything gated behind it (this is what was breaking
// the scene Delete button). Rendered via a portal to <body> so it always
// covers the viewport regardless of the triggering element's own stacking
// context (cards sit inside a scrolling grid).
export default function ConfirmModal({ message, confirmLabel = 'Delete', onConfirm, onCancel }) {
  return createPortal(
    <div className="modal-overlay" onClick={onCancel}>
      <div className="modal" onClick={(e) => e.stopPropagation()}>
        <div className="modal-message">{message}</div>
        <div className="modal-actions">
          <button className="secondary" onClick={onCancel}>
            Cancel
          </button>
          <button className="danger" onClick={onConfirm}>
            {confirmLabel}
          </button>
        </div>
      </div>
    </div>,
    document.body
  );
}
