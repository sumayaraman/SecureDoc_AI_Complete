'use client';

import { useRef, useState, useEffect, DragEvent } from 'react';
import { Shell } from '../../components/shell';
import { Card, Badge } from '../../components/ui';
import { uploadFile, getDocumentStatus, retryProcessingJob, reprocessDocument } from '../../lib/api';
import {
  UploadCloud,
  CheckCircle2,
  AlertCircle,
  AlertTriangle,
  FileText,
  Eye,
  ArrowRight,
  RefreshCw,
  Copy,
  FileX,
  ChevronDown,
  ChevronUp,
  FileSpreadsheet,
} from 'lucide-react';
import Link from 'next/link';

interface UploadItem {
  id: string;
  filename: string;
  fileSize: number;
  file?: File;
  previewUrl: string;
  isPdf: boolean;
  isImage: boolean;
  isExcel: boolean;
  status:
    | 'selected'
    | 'uploading'
    | 'extracting'
    | 'validating'
    | 'completed'
    | 'review_required'
    | 'duplicate'
    | 'unsupported'
    | 'failed';
  stageText: string;
  progress: number;
  docId?: number;
  jobId?: number;
  backendStage?: string;
  error?: string;
  result?: any;
}

const TERMINAL_STATUSES = ['PROCESSED', 'NEEDS_REVIEW', 'DUPLICATE', 'UNSUPPORTED', 'FAILED'];

function detectFlags(filename: string, mime = '') {
  const ext = filename.toLowerCase();
  const isPdf = mime === 'application/pdf' || ext.endsWith('.pdf');
  const isImage =
    mime.startsWith('image/') ||
    ext.endsWith('.jpg') ||
    ext.endsWith('.jpeg') ||
    ext.endsWith('.png') ||
    ext.endsWith('.tif') ||
    ext.endsWith('.tiff');
  const isExcel =
    ext.endsWith('.xlsx') ||
    ext.endsWith('.xls') ||
    ext.endsWith('.csv') ||
    mime.includes('spreadsheet') ||
    mime.includes('excel') ||
    mime === 'text/csv' ||
    mime === 'application/csv';
  return { isPdf, isImage, isExcel };
}

export default function Upload() {
  const ref = useRef<HTMLInputElement>(null);
  const [items, setItems] = useState<UploadItem[]>([]);
  const [isDragging, setIsDragging] = useState(false);
  const [showItemsMap, setShowItemsMap] = useState<Record<string, boolean>>({});

  useEffect(() => {
    return () => {
      items.forEach(i => {
        if (i.previewUrl) URL.revokeObjectURL(i.previewUrl);
      });
    };
  }, []);

  function applyFinalResult(itemId: string, data: any) {
    const normalizedStatus = String(data.status || '').toUpperCase();
    let targetStatus: UploadItem['status'] = 'completed';

    if (normalizedStatus === 'UNSUPPORTED') {
      targetStatus = 'unsupported';
    } else if (normalizedStatus === 'DUPLICATE' || data.duplicate) {
      targetStatus = 'duplicate';
    } else if (normalizedStatus === 'NEEDS_REVIEW') {
      targetStatus = 'review_required';
    } else if (normalizedStatus === 'FAILED') {
      targetStatus = 'failed';
    } else {
      targetStatus = 'completed';
    }

    setItems(curr =>
      curr.map(i =>
        i.id === itemId
          ? {
              ...i,
              status: targetStatus,
              progress: 100,
              docId: data.document_id ?? i.docId,
              jobId: data.processing_job_id ?? i.jobId,
              stageText:
                targetStatus === 'failed'
                  ? (data.message || data.error || 'Processing failed')
                  : 'Processing completed',
              error: targetStatus === 'failed' ? (data.message || data.error || 'Processing failed') : undefined,
              result: data,
              backendStage: data.stage || 'COMPLETED',
            }
          : i
      )
    );
  }

  function startPolling(itemId: string, docId: number) {
    let attempts = 0;
    const maxAttempts = 120;
    const pollTimer = setInterval(async () => {
      attempts++;
      try {
        const statusRes = await getDocumentStatus(docId);
        const curStatus = String(statusRes.status || '').toUpperCase();
        const curStage = String(statusRes.stage || '').toUpperCase();
        const curProgress = typeof statusRes.progress === 'number' ? statusRes.progress : 25;

        let stageText = 'Processing document...';
        let derivedStatus: UploadItem['status'] = 'extracting';

        if (curStage === 'UPLOADED' || curStage === 'QUEUED') {
          stageText = 'Queued for background processing...';
          derivedStatus = 'uploading';
        } else if (curStage === 'READING_WORKBOOK') {
          stageText = 'Reading workbook sheets...';
          derivedStatus = 'uploading';
        } else if (curStage === 'DETECTING_STRUCTURE') {
          stageText = 'Detecting invoice structure...';
          derivedStatus = 'extracting';
        } else if (curStage === 'TEXT_EXTRACTION') {
          stageText = 'Extracting PDF text & running OCR...';
          derivedStatus = 'extracting';
        } else if (curStage === 'DOCUMENT_TYPE_DETECTION') {
          stageText = 'Detecting document type...';
          derivedStatus = 'extracting';
        } else if (curStage === 'AI_EXTRACTION') {
          stageText = 'Extracting structured invoice fields...';
          derivedStatus = 'extracting';
        } else if (curStage === 'VALIDATING_TOTALS') {
          stageText = 'Validating math & required fields...';
          derivedStatus = 'validating';
        } else if (curStage === 'CHECKING_DUPLICATES') {
          stageText = 'Checking duplicate records...';
          derivedStatus = 'validating';
        }

        if (TERMINAL_STATUSES.includes(curStatus)) {
          clearInterval(pollTimer);
          applyFinalResult(itemId, statusRes);
        } else {
          setItems(curr =>
            curr.map(i =>
              i.id === itemId
                ? {
                    ...i,
                    status: derivedStatus,
                    stageText,
                    progress: curProgress,
                    backendStage: curStage,
                    docId: statusRes.document_id ?? i.docId,
                    jobId: statusRes.processing_job_id ?? i.jobId,
                  }
                : i
            )
          );
        }
      } catch {
        // Keep polling on transient network error
      }

      if (attempts >= maxAttempts) {
        clearInterval(pollTimer);
        setItems(curr =>
          curr.map(i =>
            i.id === itemId && (i.status === 'uploading' || i.status === 'extracting' || i.status === 'validating')
              ? {
                  ...i,
                  status: 'failed',
                  stageText: 'Processing timed out',
                  error: 'Document processing took longer than expected. Use Retry below.',
                }
              : i
          )
        );
      }
    }, 500);
  }

  function handleFileSelection(files: FileList | null) {
    if (!files || files.length === 0) return;
    const newItems: UploadItem[] = Array.from(files).map((file, idx) => {
      const { isPdf, isImage, isExcel } = detectFlags(file.name, file.type);
      const previewUrl = URL.createObjectURL(file);
      return {
        id: `${Date.now()}-${idx}-${file.name}`,
        filename: file.name,
        fileSize: file.size,
        file,
        previewUrl,
        isPdf,
        isImage,
        isExcel,
        status: 'uploading',
        progress: 5,
        stageText: isExcel ? 'Uploading & queuing spreadsheet...' : 'Uploading & queuing document...',
      };
    });

    setItems(prev => [...newItems, ...prev]);
    newItems.forEach(item => executeUpload(item));
  }

  async function executeUpload(item: UploadItem) {
    if (!item.file) return;
    try {
      const uploadRes = await uploadFile(item.file);
      const statusUpper = String(uploadRes.status || '').toUpperCase();

      if (uploadRes.is_batch && Array.isArray(uploadRes.items)) {
        const batchChildren: UploadItem[] = uploadRes.items.map((child: any, idx: number) => {
          const flags = detectFlags(child.filename || `batch-item-${idx}`);
          const childId = `${item.id}-child-${idx}`;
          const childFailed = String(child.status || '').toUpperCase() === 'FAILED';
          return {
            id: childId,
            filename: child.filename || `Item ${idx + 1}`,
            fileSize: 0,
            previewUrl: '',
            ...flags,
            status: childFailed ? 'failed' : 'uploading',
            progress: childFailed ? 100 : (child.progress || 5),
            docId: child.document_id,
            jobId: child.processing_job_id,
            stageText: childFailed ? (child.message || 'Invalid entry in ZIP') : 'Queued from ZIP batch...',
            error: childFailed ? (child.message || 'Invalid entry in ZIP') : undefined,
          };
        });

        setItems(curr => [
          ...batchChildren,
          ...curr.filter(i => i.id !== item.id),
        ]);

        batchChildren.forEach(child => {
          if (child.docId && child.status !== 'failed') {
            startPolling(child.id, child.docId);
          }
        });
        return;
      }

      if (TERMINAL_STATUSES.includes(statusUpper)) {
        applyFinalResult(item.id, uploadRes);
        return;
      }

      const docId = uploadRes.document_id || uploadRes.id;
      if (!docId) {
        applyFinalResult(item.id, uploadRes);
        return;
      }

      setItems(curr =>
        curr.map(i =>
          i.id === item.id
            ? {
                ...i,
                docId,
                jobId: uploadRes.processing_job_id,
                progress: uploadRes.progress || 5,
                stageText: 'Queued for background extraction...',
              }
            : i
        )
      );
      startPolling(item.id, docId);
    } catch (err: any) {
      const errorMessage = err?.message || 'Upload failed. Please verify the file format and try again.';
      setItems(curr =>
        curr.map(i =>
          i.id === item.id
            ? {
                ...i,
                status: 'failed',
                progress: 100,
                stageText: 'Upload failed',
                error: errorMessage,
              }
            : i
        )
      );
    }
  }

  async function handleRetry(item: UploadItem) {
    setItems(curr =>
      curr.map(i =>
        i.id === item.id
          ? {
              ...i,
              status: 'uploading',
              progress: 5,
              stageText: 'Re-queuing processing job...',
              error: undefined,
            }
          : i
      )
    );

    if (item.jobId || item.docId) {
      try {
        const res = item.jobId
          ? await retryProcessingJob(item.jobId)
          : await reprocessDocument(item.docId!);
        const docId = res.document_id || item.docId!;
        setItems(curr =>
          curr.map(i =>
            i.id === item.id ? { ...i, docId, jobId: res.processing_job_id } : i
          )
        );
        startPolling(item.id, docId);
        return;
      } catch (err: any) {
        setItems(curr =>
          curr.map(i =>
            i.id === item.id
              ? { ...i, status: 'failed', stageText: 'Retry failed', error: err?.message || 'Retry failed' }
              : i
          )
        );
        return;
      }
    }

    executeUpload(item);
  }

  function toggleLineItems(id: string) {
    setShowItemsMap(prev => ({ ...prev, [id]: !prev[id] }));
  }

  function fmtMoney(val: any, currency: string | null | undefined) {
    if (val === null || val === undefined) return 'Missing';
    return `${currency ? `${currency} ` : ''}${Number(val).toLocaleString(undefined, { minimumFractionDigits: 2 })}`;
  }

  return (
    <Shell>
      <div>
        <p className="text-sm font-medium text-[#4ADE80]">Document intake</p>
        <h1 className="mt-1 text-2xl font-bold text-white">Upload invoices</h1>
        <p className="mt-1 text-sm text-[#A7F3D0]">
          SecureDoc AI extracts text, performs OCR, detects invoice fields, and verifies calculations asynchronously.
        </p>
      </div>

      <Card
        onDragOver={(e: DragEvent<HTMLDivElement>) => {
          e.preventDefault();
          setIsDragging(true);
        }}
        onDragLeave={(e: DragEvent<HTMLDivElement>) => {
          e.preventDefault();
          setIsDragging(false);
        }}
        onDrop={(e: DragEvent<HTMLDivElement>) => {
          e.preventDefault();
          setIsDragging(false);
          handleFileSelection(e.dataTransfer.files);
        }}
        className={`mt-6 border-2 border-dashed p-10 text-center transition-all duration-200 ${
          isDragging
            ? 'scale-[1.01] border-[#4ADE80] bg-[#064E3B] shadow-glow'
            : 'border-[#22C55E] hover:border-[#4ADE80]'
        }`}
      >
        <input
          ref={ref}
          type="file"
          multiple
          accept="application/pdf,image/jpeg,image/png,image/tiff,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet,application/vnd.ms-excel,text/csv,application/csv,application/zip,application/x-zip-compressed,.tif,.tiff,.xlsx,.xls,.csv,.zip"
          className="hidden"
          onChange={e => {
            handleFileSelection(e.target.files);
            e.target.value = '';
          }}
          aria-label="Upload invoice documents"
        />

        <div
          className={`mx-auto grid h-16 w-16 place-items-center rounded-xl border border-[#22C55E] transition-transform duration-200 ${
            isDragging ? 'scale-110 bg-[#22C55E] text-black' : 'bg-[#022C22] text-[#4ADE80]'
          }`}
        >
          <UploadCloud size={32} />
        </div>

        <p className="mt-4 text-base font-bold text-white">
          {isDragging ? 'Release to upload invoices' : 'Drop invoices here or browse'}
        </p>
        <p className="mt-1 text-sm text-[#A7F3D0]">
          Supports PDF, JPG, PNG, TIFF, Excel (.xlsx, .xls), CSV, and ZIP batches
        </p>

        <button
          onClick={() => ref.current?.click()}
          className="mt-5 rounded-xl bg-[#22C55E] px-5 py-2.5 text-sm font-semibold text-black transition-all hover:bg-[#4ADE80] focus:outline-none focus:ring-2 focus:ring-[#4ADE80] active:scale-95"
        >
          Choose files
        </button>
      </Card>

      {items.length > 0 && (
        <div className="mt-8 space-y-6">
          <div className="flex items-center justify-between">
            <h2 className="text-lg font-bold text-white">
              {items.some(i => i.status === 'uploading' || i.status === 'extracting' || i.status === 'validating')
                ? `Processing Queue (${items.length} ${items.length === 1 ? 'document' : 'documents'})`
                : `Uploaded Documents (${items.length} ${items.length === 1 ? 'document' : 'documents'})`}
            </h2>
            <button
              onClick={() => ref.current?.click()}
              className="text-xs font-semibold text-[#4ADE80] hover:underline"
            >
              + Upload more
            </button>
          </div>

          {items.map(item => {
            const isProcessing =
              item.status === 'uploading' ||
              item.status === 'extracting' ||
              item.status === 'validating';

            return (
              <Card key={item.id} className="animate-pop-in overflow-hidden">
                <div className="grid grid-cols-1 divide-y divide-[#22C55E]/30 lg:grid-cols-[280px_1fr] lg:divide-x lg:divide-y-0">
                  <div className="flex flex-col justify-between bg-[#022C22]/70 p-5">
                    <div>
                      <div className="flex items-center gap-2 overflow-hidden">
                        {item.isExcel ? (
                          <FileSpreadsheet size={18} className="shrink-0 text-[#4ADE80]" />
                        ) : (
                          <FileText size={18} className="shrink-0 text-[#4ADE80]" />
                        )}
                        <p className="truncate text-sm font-semibold text-white" title={item.filename}>
                          {item.filename}
                        </p>
                      </div>
                      <p className="mt-1 text-xs text-[#6EE7B7]/80">
                        {item.fileSize > 0 ? `${(item.fileSize / 1024).toFixed(0)} KB • ` : ''}
                        {item.isPdf ? 'PDF' : item.isImage ? 'Image' : item.isExcel ? 'Spreadsheet' : 'Document'}
                      </p>

                      <div className="mt-4">
                        {item.isImage && item.previewUrl && !item.filename.toLowerCase().match(/\.tiff?$/) ? (
                          <div className="flex h-44 w-full items-center justify-center overflow-hidden rounded-xl border border-[#22C55E]/60 bg-black p-1">
                            <img src={item.previewUrl} alt={item.filename} className="max-h-full max-w-full object-contain" />
                          </div>
                        ) : item.isExcel ? (
                          <div className="flex h-44 w-full flex-col items-center justify-center rounded-xl border border-[#22C55E]/60 bg-[#052E16] p-4 text-center">
                            <div className="mb-2 flex h-12 w-12 items-center justify-center rounded-xl border border-[#22C55E]/50 bg-[#022C22] text-[#4ADE80]">
                              <FileSpreadsheet size={28} />
                            </div>
                            <span className="text-xs font-bold text-white">Spreadsheet Document</span>
                            {item.result?.sheet_name && (
                              <span className="mt-2 inline-flex items-center rounded-full bg-[#22C55E] px-2.5 py-0.5 text-[10px] font-bold text-black">
                                Sheet: {item.result.sheet_name}
                              </span>
                            )}
                          </div>
                        ) : (
                          <div className="flex h-44 w-full flex-col items-center justify-center rounded-xl border border-[#22C55E]/60 bg-[#052E16] p-4 text-center">
                            <div className="mb-2 flex h-12 w-12 items-center justify-center rounded-xl border border-[#22C55E]/50 bg-[#022C22] text-[#4ADE80]">
                              <FileText size={28} />
                            </div>
                            <span className="text-xs font-semibold text-white">
                              {item.isImage ? 'TIFF Image Document' : 'PDF Document'}
                            </span>
                            {item.previewUrl && item.isPdf && (
                              <a
                                href={item.previewUrl}
                                target="_blank"
                                rel="noreferrer"
                                className="mt-3 inline-flex items-center gap-1 text-xs font-medium text-[#4ADE80] hover:underline"
                              >
                                <Eye size={12} /> Preview in browser
                              </a>
                            )}
                          </div>
                        )}
                      </div>
                    </div>

                    <div className="mt-4 flex items-center justify-between border-t border-[#22C55E]/30 pt-3 text-xs text-[#6EE7B7]/80">
                      <span>Status</span>
                      <span className="text-[11px] font-semibold uppercase tracking-wider text-white">
                        {item.status.replace('_', ' ')}
                      </span>
                    </div>
                  </div>

                  <div className="p-6">
                    {isProcessing && (
                      <div className="space-y-5">
                        <div className="flex items-center justify-between">
                          <div>
                            <h3 className="text-base font-bold text-white">Processing document</h3>
                            <p className="mt-0.5 text-xs text-[#A7F3D0]">{item.stageText}</p>
                          </div>
                          <Badge tone={item.backendStage === 'UPLOADED' || item.backendStage === 'QUEUED' ? 'slate' : 'blue'}>
                            {item.progress}%
                          </Badge>
                        </div>

                        <div className="h-2 w-full overflow-hidden rounded-full bg-[#022C22]">
                          <div
                            className="animate-shimmer h-full transition-all duration-300"
                            style={{ width: `${Math.max(8, item.progress)}%` }}
                          />
                        </div>

                        <div className="space-y-3 pt-2 text-sm">
                          <div className="flex items-center gap-3">
                            <CheckCircle2 size={18} className="shrink-0 text-[#4ADE80]" />
                            <span className="font-medium text-[#D1FAE5]">File validated & queued</span>
                          </div>
                          <div className="flex items-center gap-3">
                            <div className="animate-subtle-glow flex h-4 w-4 shrink-0 items-center justify-center rounded-full bg-[#38BDF8]">
                              <div className="animate-pulse-dot h-1.5 w-1.5 rounded-full bg-black" />
                            </div>
                            <span className="font-semibold text-[#38BDF8]">{item.stageText}</span>
                          </div>
                        </div>
                      </div>
                    )}

                    {item.status === 'completed' && item.result && (
                      <div className="animate-pop-in space-y-5">
                        <div className="flex items-center justify-between">
                          <div className="flex items-center gap-2 text-base font-bold text-[#4ADE80]">
                            <CheckCircle2 size={22} className="text-[#4ADE80]" />
                            <span>Invoice processed successfully</span>
                          </div>
                          <Badge tone="green">PROCESSED</Badge>
                        </div>

                        <div className="grid grid-cols-2 gap-3 rounded-xl border border-[#22C55E]/50 bg-[#022C22] p-4 sm:grid-cols-4">
                          <div>
                            <span className="block text-[11px] font-medium uppercase text-[#6EE7B7]/80">Invoice #</span>
                            <span className="text-sm font-bold text-white">{item.result.invoice_number || 'Missing'}</span>
                          </div>
                          <div>
                            <span className="block text-[11px] font-medium uppercase text-[#6EE7B7]/80">Supplier</span>
                            <span className="block truncate text-sm font-bold text-white">{item.result.vendor || 'Missing'}</span>
                          </div>
                          <div>
                            <span className="block text-[11px] font-medium uppercase text-[#6EE7B7]/80">Date</span>
                            <span className="text-sm font-bold text-white">{item.result.date || 'Missing'}</span>
                          </div>
                          <div>
                            <span className="block text-[11px] font-medium uppercase text-[#6EE7B7]/80">Total</span>
                            <span className="text-sm font-extrabold text-[#4ADE80]">
                              {fmtMoney(item.result.amount, item.result.currency)}
                            </span>
                          </div>
                        </div>

                        {item.result.items && item.result.items.length > 0 && (
                          <div className="border-t border-[#22C55E]/30 pt-3">
                            <button
                              onClick={() => toggleLineItems(item.id)}
                              className="flex items-center gap-1.5 text-xs font-semibold text-[#4ADE80] hover:underline"
                            >
                              {showItemsMap[item.id] ? <ChevronUp size={14} /> : <ChevronDown size={14} />}
                              {showItemsMap[item.id] ? 'Hide' : 'Show'} Extracted Line Items ({item.result.items.length})
                            </button>
                            {showItemsMap[item.id] && (
                              <div className="mt-3 space-y-2 rounded-xl border border-[#22C55E]/40 bg-[#022C22] p-3 text-xs">
                                {item.result.items.map((it: any, idx: number) => (
                                  <div
                                    key={idx}
                                    className="flex items-center justify-between border-b border-[#22C55E]/25 py-1 last:border-none"
                                  >
                                    <span className="font-medium text-[#D1FAE5]">
                                      {it.description} × {it.quantity}
                                    </span>
                                    <span className="font-bold text-[#4ADE80]">
                                      {fmtMoney(it.total, item.result?.currency)}
                                    </span>
                                  </div>
                                ))}
                              </div>
                            )}
                          </div>
                        )}

                        <div className="flex items-center gap-3 pt-2">
                          <Link
                            href={`/invoices/${item.result.id}`}
                            className="inline-flex items-center gap-2 rounded-xl bg-[#22C55E] px-4 py-2.5 text-sm font-semibold text-black transition hover:bg-[#4ADE80]"
                          >
                            View Invoice <ArrowRight size={16} />
                          </Link>
                          <button
                            onClick={() => ref.current?.click()}
                            className="rounded-xl border border-[#22C55E] bg-transparent px-4 py-2.5 text-sm font-semibold text-[#4ADE80] transition hover:bg-[#022C22]"
                          >
                            Upload Another
                          </button>
                        </div>
                      </div>
                    )}

                    {item.status === 'review_required' && item.result && (
                      <div className="animate-pop-in space-y-4">
                        <div className="flex items-center justify-between">
                          <div className="flex items-center gap-2 text-base font-bold text-[#F59E0B]">
                            <AlertTriangle size={22} className="text-[#F59E0B]" />
                            <span>Review Required</span>
                          </div>
                          <Badge tone="amber">NEEDS REVIEW</Badge>
                        </div>

                        <div className="space-y-1.5 rounded-xl border border-[#F59E0B]/70 bg-[#022C22] p-4 text-xs text-[#FCD34D]">
                          <p className="font-bold text-white">Why this invoice requires attention:</p>
                          {item.result.review_reasons && item.result.review_reasons.length > 0 ? (
                            <ul className="list-inside list-disc space-y-1">
                              {item.result.review_reasons.map((reason: string, idx: number) => (
                                <li key={idx}>{reason}</li>
                              ))}
                            </ul>
                          ) : (
                            <p>{item.result.validation?.message || 'Extracted values require verification.'}</p>
                          )}
                        </div>

                        <div className="grid grid-cols-2 gap-3 rounded-xl border border-[#22C55E]/50 bg-[#022C22] p-3 text-xs sm:grid-cols-4">
                          <div>
                            <span className="block text-[#6EE7B7]/80">Invoice #</span>
                            <span className="font-semibold text-white">{item.result.invoice_number || 'Missing'}</span>
                          </div>
                          <div>
                            <span className="block text-[#6EE7B7]/80">Supplier</span>
                            <span className="font-semibold text-white">{item.result.vendor || 'Missing'}</span>
                          </div>
                          <div>
                            <span className="block text-[#6EE7B7]/80">Total</span>
                            <span className="font-semibold text-[#4ADE80]">{fmtMoney(item.result.amount, item.result.currency)}</span>
                          </div>
                          <div>
                            <span className="block text-[#6EE7B7]/80">Confidence</span>
                            <span className="font-semibold text-[#F59E0B]">{Number(item.result.confidence || 0).toFixed(0)}%</span>
                          </div>
                        </div>

                        <div className="flex items-center gap-3 pt-2">
                          <Link
                            href={`/invoices/${item.result.id}`}
                            className="inline-flex items-center gap-2 rounded-xl bg-[#22C55E] px-4 py-2.5 text-sm font-semibold text-black transition hover:bg-[#4ADE80]"
                          >
                            Review & Correct <ArrowRight size={16} />
                          </Link>
                          <button
                            onClick={() => ref.current?.click()}
                            className="rounded-xl border border-[#22C55E] bg-transparent px-4 py-2.5 text-sm font-semibold text-[#4ADE80] transition hover:bg-[#022C22]"
                          >
                            Upload Another
                          </button>
                        </div>
                      </div>
                    )}

                    {item.status === 'duplicate' && item.result && (() => {
                      const existingInvId =
                        item.result.duplicate_of || item.result.existing_invoice_id || item.result.duplicate_invoice_id;
                      const hasValidExistingInvoice = !!existingInvId && Number(existingInvId) > 0;
                      const dupInvoiceNumber = item.result.duplicate_invoice_number || item.result.invoice_number;
                      return (
                        <div className="animate-pop-in space-y-4">
                          <div className="flex items-center justify-between">
                            <div className="flex items-center gap-2 text-base font-bold text-[#EF4444]">
                              <Copy size={22} className="text-[#EF4444]" />
                              <span>Possible Duplicate Detected</span>
                            </div>
                            <Badge tone="red">DUPLICATE</Badge>
                          </div>
                          <div className="space-y-1.5 rounded-xl border border-[#EF4444] bg-[#EF4444]/15 p-4 text-xs text-[#FCA5A5]">
                            <p className="font-bold text-white">
                              {dupInvoiceNumber
                                ? `Invoice #${dupInvoiceNumber} matches an existing record.`
                                : 'An identical document matches an existing invoice.'}
                            </p>
                            {item.result.duplicate_vendor && <p>Existing Supplier: {item.result.duplicate_vendor}</p>}
                            {item.result.duplicate_total !== null && item.result.duplicate_total !== undefined && (
                              <p>Existing Amount: {fmtMoney(item.result.duplicate_total, item.result.currency)}</p>
                            )}
                          </div>
                          <div className="flex flex-wrap items-center gap-3 pt-2">
                            {hasValidExistingInvoice && (
                              <Link
                                href={`/invoices/${existingInvId}`}
                                className="inline-flex items-center gap-2 rounded-xl bg-[#22C55E] px-4 py-2.5 text-sm font-semibold text-black transition hover:bg-[#4ADE80]"
                              >
                                View Existing Invoice <ArrowRight size={16} />
                              </Link>
                            )}
                            {item.result.id && Number(item.result.id) > 0 && (
                              <Link
                                href={`/invoices/${item.result.id}`}
                                className="rounded-xl border border-[#22C55E] bg-transparent px-4 py-2.5 text-sm font-semibold text-[#4ADE80] transition hover:bg-[#022C22]"
                              >
                                Inspect Upload
                              </Link>
                            )}
                          </div>
                        </div>
                      );
                    })()}

                    {item.status === 'unsupported' && (
                      <div className="animate-pop-in space-y-4">
                        <div className="flex items-center justify-between">
                          <div className="flex items-center gap-2 text-base font-bold text-[#9CA3AF]">
                            <FileX size={22} className="text-[#9CA3AF]" />
                            <span>{item.isExcel ? 'Unsupported Spreadsheet' : 'Unsupported Document'}</span>
                          </div>
                          <Badge tone="slate">UNSUPPORTED</Badge>
                        </div>
                        <div className="space-y-2 rounded-xl border border-[#9CA3AF]/50 bg-[#022C22] p-4 text-xs text-[#D1FAE5]">
                          <p className="text-sm font-bold text-white">
                            {item.result?.message || "We couldn't identify this file as a supported invoice or receipt."}
                          </p>
                        </div>
                        <button
                          onClick={() => ref.current?.click()}
                          className="inline-flex items-center gap-2 rounded-xl bg-[#22C55E] px-4 py-2.5 text-sm font-semibold text-black transition hover:bg-[#4ADE80]"
                        >
                          <UploadCloud size={16} /> Upload another file
                        </button>
                      </div>
                    )}

                    {item.status === 'failed' && (
                      <div className="animate-shake space-y-4">
                        <div className="flex items-center justify-between">
                          <div className="flex items-center gap-2 text-base font-bold text-[#EF4444]">
                            <AlertCircle size={22} className="text-[#EF4444]" />
                            <span>Processing Failed</span>
                          </div>
                          <Badge tone="red">FAILED</Badge>
                        </div>
                        <div className="rounded-xl border border-[#EF4444] bg-[#EF4444]/15 p-4 text-xs text-[#FCA5A5]">
                          <p className="font-bold text-white">We couldn't process this document.</p>
                          <p className="mt-1">{item.error}</p>
                        </div>
                        <div className="flex items-center gap-3 pt-2">
                          <button
                            onClick={() => handleRetry(item)}
                            className="inline-flex items-center gap-2 rounded-xl bg-[#22C55E] px-4 py-2.5 text-sm font-semibold text-black transition hover:bg-[#4ADE80]"
                          >
                            <RefreshCw size={16} /> Retry Job
                          </button>
                          <button
                            onClick={() => ref.current?.click()}
                            className="rounded-xl border border-[#22C55E] bg-transparent px-4 py-2.5 text-sm font-semibold text-[#4ADE80] transition hover:bg-[#022C22]"
                          >
                            Upload Another
                          </button>
                        </div>
                      </div>
                    )}
                  </div>
                </div>
              </Card>
            );
          })}
        </div>
      )}
    </Shell>
  );
}
