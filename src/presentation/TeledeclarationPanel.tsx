import React, { useEffect, useState } from 'react';
import { getHtmlLanguage, translateBusinessText, useInterfaceLanguage } from './localization';

interface ValidationIssue {
  code: string;
  severity: 'BLOCKING' | 'WARNING';
  message: string;
}

interface G50Teledeclaration {
  regime: 'DGI_JIBAYA_G50';
  period: string;
  declarantType: 'PM' | 'PP';
  dueDate: string;
  entityName: string;
  fiscalIdNormalized: string | null;
  readyForSubmission: boolean;
  issues: ValidationIssue[];
  summary: {
    tvaCollectedMillimes: number;
    tvaDeductibleMillimes: number;
    tvaDueMillimes: number;
    tvaCreditMillimes: number;
    rsWithholdingMillimes: number;
    irppSalariesMillimes: number;
    cssSalariesMillimes: number;
    tfpMillimes: number;
    foprolosMillimes: number;
    tclMillimes: number;
    stampDutyMillimes: number;
    totalPayableMillimes: number;
    totalPayableTnd: number;
  };
  xmlContent: string;
  fileName: string;
  sha256: string;
}

interface TejTeledeclaration {
  regime: 'DGI_TEJ_RS';
  period: string;
  dueDate: string;
  entityName: string;
  fiscalIdNormalized: string | null;
  readyForSubmission: boolean;
  issues: ValidationIssue[];
  certificateCount: number;
  totalGrossTtcMillimes: number;
  totalWithholdingMillimes: number;
  totalNetPayableMillimes: number;
  operations: Array<{
    certificateNumber: string;
    beneficiaryName: string;
    beneficiaryFiscalId: string | null;
    category: string;
    grossAmountTtc: number;
    withholdingRate: number;
    withholdingAmount: number;
    netPayable: number;
    sourceReference: string;
  }>;
  xmlContent: string;
  fileName: string;
  sha256: string;
}

interface CnssTeledeclaration {
  regime: 'CNSS_DS_TRIMESTRIELLE';
  quarter: string;
  months: [string, string, string];
  dueDate: string;
  entityName: string;
  employerCnssNormalized: string | null;
  readyForSubmission: boolean;
  issues: ValidationIssue[];
  employeeCount: number;
  totalGrossQuarterMillimes: number;
  totalEmployeeCnssMillimes: number;
  totalEmployerCnssMillimes: number;
  totalWorkAccidentMillimes: number;
  totalCnssDueMillimes: number;
  rows: Array<{
    fullName: string;
    cin: string | null;
    cnssNumber: string | null;
    month1Gross: number;
    month2Gross: number;
    month3Gross: number;
    quarterTotalGross: number;
    employeeCnss: number;
    employerCnss: number;
    workAccident: number;
  }>;
  txtContent: string;
  xmlContent: string;
  txtFileName: string;
  xmlFileName: string;
  sha256: string;
}

interface TeledeclarationPanelProps {
  accessToken: string | null;
  entityId: string | null;
  period: string;
  refreshVersion: number;
}

function downloadTextFile(fileName: string, content: string, mimeType: string) {
  const blob = new Blob([content], { type: `${mimeType};charset=utf-8` });
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = fileName;
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
  URL.revokeObjectURL(url);
}

function formatMillimesTnd(millimes: number, locale: string): string {
  return `${(millimes / 1000).toLocaleString(locale, {
    minimumFractionDigits: 3,
    maximumFractionDigits: 3,
  })} TND`;
}

function defaultQuarterForPeriod(period: string): string {
  const [year, monthStr] = period.split('-');
  const month = Number(monthStr) || 1;
  const q = Math.ceil(month / 3);
  return `${year}-T${q}`;
}

export default function TeledeclarationPanel({
  accessToken,
  entityId,
  period,
  refreshVersion,
}: TeledeclarationPanelProps) {
  const language = useInterfaceLanguage();
  const text = (value: string) => translateBusinessText(language, value);
  const locale = getHtmlLanguage(language);

  const [activeTab, setActiveTab] = useState<'G50' | 'TEJ' | 'CNSS'>('G50');
  const [declarantType, setDeclarantType] = useState<'PM' | 'PP'>('PM');
  const [tfpRate, setTfpRate] = useState<'1' | '2'>('2');
  const [quarter, setQuarter] = useState<string>(() => defaultQuarterForPeriod(period));
  const [employerCnss, setEmployerCnss] = useState<string>(() => {
    try {
      return (entityId && localStorage.getItem(`safe_cnss_affiliation_${entityId}`)) || '1234567-89';
    } catch {
      return '1234567-89';
    }
  });

  const [g50, setG50] = useState<G50Teledeclaration | null>(null);
  const [tej, setTej] = useState<TejTeledeclaration | null>(null);
  const [cnss, setCnss] = useState<CnssTeledeclaration | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    setQuarter(defaultQuarterForPeriod(period));
  }, [period]);

  useEffect(() => {
    if (!accessToken || !entityId) return;
    const controller = new AbortController();
    setLoading(true);
    setError('');

    const load = async () => {
      try {
        let url = '';
        if (activeTab === 'G50') {
          url = `/api/taxation/teledeclarations/g50?period=${encodeURIComponent(period)}&declarantType=${declarantType}&tfpRate=${tfpRate}`;
        } else if (activeTab === 'TEJ') {
          url = `/api/taxation/teledeclarations/tej?period=${encodeURIComponent(period)}`;
        } else {
          const qs = new URLSearchParams({ quarter });
          if (employerCnss.trim()) qs.set('employerCnss', employerCnss.trim());
          url = `/api/taxation/teledeclarations/cnss?${qs.toString()}`;
        }
        const res = await fetch(url, {
          headers: { Authorization: `Bearer ${accessToken}` },
          signal: controller.signal,
        });
        const data = await res.json();
        if (!res.ok) {
          throw new Error(typeof data?.error === 'string' ? data.error : 'Erreur de chargement télédéclaration.');
        }
        if (activeTab === 'G50') setG50(data as G50Teledeclaration);
        else if (activeTab === 'TEJ') setTej(data as TejTeledeclaration);
        else setCnss(data as CnssTeledeclaration);
      } catch (err) {
        if (!controller.signal.aborted) {
          setError(err instanceof Error ? err.message : 'Erreur de télédéclaration.');
        }
      } finally {
        if (!controller.signal.aborted) setLoading(false);
      }
    };

    void load();
    return () => controller.abort();
  }, [accessToken, entityId, activeTab, period, declarantType, tfpRate, quarter, employerCnss, refreshVersion]);

  const cardStyle: React.CSSProperties = {
    background: '#FFFFFF',
    border: '1px solid #E2E8F0',
    borderRadius: '10px',
    padding: '16px',
  };

  const tabButtonStyle = (selected: boolean): React.CSSProperties => ({
    padding: '8px 14px',
    borderRadius: '6px',
    border: selected ? '1px solid #0F172A' : '1px solid #CBD5E1',
    background: selected ? '#0F172A' : '#F8FAFC',
    color: selected ? '#FFFFFF' : '#334155',
    fontWeight: 700,
    fontSize: '0.82rem',
    cursor: 'pointer',
  });

  const renderIssues = (issues: ValidationIssue[]) => {
    if (issues.length === 0) return null;
    return (
      <div style={{ display: 'grid', gap: '6px', marginTop: '10px' }}>
        {issues.map((issue, idx) => (
          <div
            key={`${issue.code}-${idx}`}
            role={issue.severity === 'BLOCKING' ? 'alert' : 'status'}
            style={{
              padding: '8px 12px',
              borderRadius: '6px',
              fontSize: '0.82rem',
              fontWeight: 600,
              border: issue.severity === 'BLOCKING' ? '1px solid #FECACA' : '1px solid #FDE68A',
              background: issue.severity === 'BLOCKING' ? '#FEF2F2' : '#FFFBEB',
              color: issue.severity === 'BLOCKING' ? '#991B1B' : '#92400E',
            }}
          >
            [{issue.severity === 'BLOCKING' ? 'BLOQUANT' : 'AVERTISSEMENT'}] {issue.message}
          </div>
        ))}
      </div>
    );
  };

  return (
    <div style={cardStyle}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '10px', marginBottom: '14px' }}>
        <div>
          <h2 style={{ margin: 0, fontSize: '1.1rem', fontWeight: 800, color: '#0F172A' }}>
            {text('Télédéclarations Officielles Tunisie (DGI Jibaya · TEJ · CNSS DS)')}
          </h2>
          <p style={{ margin: '4px 0 0', fontSize: '0.8rem', color: '#64748B' }}>
            {text('Génération XML / TXT conforme aux cahiers des charges tunisiens, calculs au millime exact et contrôles légaux bloquants.')}
          </p>
        </div>
        <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
          <button type="button" style={tabButtonStyle(activeTab === 'G50')} onClick={() => setActiveTab('G50')}>
            G50 Mensuelle (Jibaya)
          </button>
          <button type="button" style={tabButtonStyle(activeTab === 'TEJ')} onClick={() => setActiveTab('TEJ')}>
            TEJ Retenues à la Source
          </button>
          <button type="button" style={tabButtonStyle(activeTab === 'CNSS')} onClick={() => setActiveTab('CNSS')}>
            CNSS DS Trimestrielle
          </button>
        </div>
      </div>

      {activeTab === 'G50' && (
        <div style={{ display: 'flex', gap: '12px', flexWrap: 'wrap', alignItems: 'center', marginBottom: '12px', padding: '10px', background: '#F8FAFC', borderRadius: '8px' }}>
          <label style={{ fontSize: '0.82rem', fontWeight: 700, color: '#334155', display: 'flex', alignItems: 'center', gap: '6px' }}>
            Régime déclarant :
            <select value={declarantType} onChange={(e) => setDeclarantType(e.target.value as 'PM' | 'PP')} style={{ padding: '4px 8px', borderRadius: '6px', border: '1px solid #CBD5E1' }}>
              <option value="PM">Personne Morale (échéance le 28 M+1)</option>
              <option value="PP">Personne Physique (échéance le 15 M+1)</option>
            </select>
          </label>
          <label style={{ fontSize: '0.82rem', fontWeight: 700, color: '#334155', display: 'flex', alignItems: 'center', gap: '6px' }}>
            Taux TFP :
            <select value={tfpRate} onChange={(e) => setTfpRate(e.target.value as '1' | '2')} style={{ padding: '4px 8px', borderRadius: '6px', border: '1px solid #CBD5E1' }}>
              <option value="1">1 % (Industrie)</option>
              <option value="2">2 % (Services / Commerce)</option>
            </select>
          </label>
        </div>
      )}

      {activeTab === 'CNSS' && (
        <div style={{ display: 'flex', gap: '12px', flexWrap: 'wrap', alignItems: 'center', marginBottom: '12px', padding: '10px', background: '#F8FAFC', borderRadius: '8px' }}>
          <label style={{ fontSize: '0.82rem', fontWeight: 700, color: '#334155', display: 'flex', alignItems: 'center', gap: '6px' }}>
            Trimestre :
            <input
              type="text"
              value={quarter}
              onChange={(e) => setQuarter(e.target.value.toUpperCase())}
              placeholder="2026-T4"
              style={{ width: '100px', padding: '4px 8px', borderRadius: '6px', border: '1px solid #CBD5E1' }}
            />
          </label>
          <label style={{ fontSize: '0.82rem', fontWeight: 700, color: '#334155', display: 'flex', alignItems: 'center', gap: '6px' }}>
            N° Affiliation Employeur CNSS :
            <input
              type="text"
              value={employerCnss}
              onChange={(e) => {
                const val = e.target.value;
                setEmployerCnss(val);
                try {
                  if (entityId) localStorage.setItem(`safe_cnss_affiliation_${entityId}`, val);
                } catch {}
              }}
              placeholder="ex: 1234567-89"
              style={{ width: '150px', padding: '4px 8px', borderRadius: '6px', border: '1px solid #CBD5E1' }}
            />
          </label>
        </div>
      )}

      {loading && <div role="status" style={{ padding: '12px', color: '#475569' }}>Contrôle réglementaire et préparation du fichier en cours…</div>}
      {!loading && error && <div role="alert" style={{ padding: '10px', borderRadius: '6px', background: '#FEF2F2', color: '#991B1B', border: '1px solid #FECACA' }}>{error}</div>}

      {!loading && !error && activeTab === 'G50' && g50 && (
        <div>
          <div style={{ display: 'flex', justifyContent: 'space-between', flexWrap: 'wrap', gap: '10px', alignItems: 'center' }}>
            <div style={{ fontSize: '0.85rem', color: '#334155' }}>
              <strong>{g50.entityName}</strong> · MF : <code>{g50.fiscalIdNormalized ?? 'NON RENSEIGNÉ'}</code> · Échéance légale : <strong>{g50.dueDate}</strong>
            </div>
            <button
              type="button"
              disabled={!g50.readyForSubmission}
              onClick={() => downloadTextFile(g50.fileName, g50.xmlContent, 'application/xml')}
              style={{
                background: g50.readyForSubmission ? '#15803D' : '#94A3B8',
                color: '#FFFFFF',
                border: 'none',
                borderRadius: '6px',
                padding: '8px 14px',
                fontWeight: 700,
                fontSize: '0.82rem',
                cursor: g50.readyForSubmission ? 'pointer' : 'not-allowed',
              }}
            >
              ⬇ Télécharger XML G50 Jibaya ({g50.fileName})
            </button>
          </div>
          {renderIssues(g50.issues)}
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(170px, 1fr))', gap: '10px', marginTop: '12px' }}>
            <div style={{ padding: '10px', background: '#F8FAFC', borderRadius: '8px' }}><small>TVA Nette Due</small><div style={{ fontWeight: 800 }}>{formatMillimesTnd(g50.summary.tvaDueMillimes, locale)}</div></div>
            <div style={{ padding: '10px', background: '#F8FAFC', borderRadius: '8px' }}><small>Crédit TVA</small><div style={{ fontWeight: 800 }}>{formatMillimesTnd(g50.summary.tvaCreditMillimes, locale)}</div></div>
            <div style={{ padding: '10px', background: '#F8FAFC', borderRadius: '8px' }}><small>RS Fournisseurs</small><div style={{ fontWeight: 800 }}>{formatMillimesTnd(g50.summary.rsWithholdingMillimes, locale)}</div></div>
            <div style={{ padding: '10px', background: '#F8FAFC', borderRadius: '8px' }}><small>IRPP + CSS Salaires</small><div style={{ fontWeight: 800 }}>{formatMillimesTnd(g50.summary.irppSalariesMillimes + g50.summary.cssSalariesMillimes, locale)}</div></div>
            <div style={{ padding: '10px', background: '#F8FAFC', borderRadius: '8px' }}><small>TFP + FOPROLOS</small><div style={{ fontWeight: 800 }}>{formatMillimesTnd(g50.summary.tfpMillimes + g50.summary.foprolosMillimes, locale)}</div></div>
            <div style={{ padding: '10px', background: '#F8FAFC', borderRadius: '8px' }}><small>TCL + Timbre</small><div style={{ fontWeight: 800 }}>{formatMillimesTnd(g50.summary.tclMillimes + g50.summary.stampDutyMillimes, locale)}</div></div>
            <div style={{ padding: '10px', background: '#EFF6FF', borderRadius: '8px', border: '1px solid #BFDBFE' }}><small>Total à payer G50</small><div style={{ fontWeight: 900, color: '#1E3A8A' }}>{formatMillimesTnd(g50.summary.totalPayableMillimes, locale)}</div></div>
          </div>
          <div style={{ marginTop: '8px', fontSize: '0.75rem', color: '#64748B' }}>SHA-256 : <code>{g50.sha256}</code></div>
        </div>
      )}

      {!loading && !error && activeTab === 'TEJ' && tej && (
        <div>
          <div style={{ display: 'flex', justifyContent: 'space-between', flexWrap: 'wrap', gap: '10px', alignItems: 'center' }}>
            <div style={{ fontSize: '0.85rem', color: '#334155' }}>
              <strong>{tej.certificateCount}</strong> certificat(s) RS émis · Total retenu : <strong>{formatMillimesTnd(tej.totalWithholdingMillimes, locale)}</strong> · Échéance : <strong>{tej.dueDate}</strong>
            </div>
            <button
              type="button"
              disabled={!tej.readyForSubmission}
              onClick={() => downloadTextFile(tej.fileName, tej.xmlContent, 'application/xml')}
              style={{
                background: tej.readyForSubmission ? '#15803D' : '#94A3B8',
                color: '#FFFFFF',
                border: 'none',
                borderRadius: '6px',
                padding: '8px 14px',
                fontWeight: 700,
                fontSize: '0.82rem',
                cursor: tej.readyForSubmission ? 'pointer' : 'not-allowed',
              }}
            >
              ⬇ Télécharger XML TEJ ({tej.fileName})
            </button>
          </div>
          {renderIssues(tej.issues)}
          <div style={{ marginTop: '8px', fontSize: '0.75rem', color: '#64748B' }}>SHA-256 : <code>{tej.sha256}</code></div>
        </div>
      )}

      {!loading && !error && activeTab === 'CNSS' && cnss && (
        <div>
          <div style={{ display: 'flex', justifyContent: 'space-between', flexWrap: 'wrap', gap: '10px', alignItems: 'center' }}>
            <div style={{ fontSize: '0.85rem', color: '#334155' }}>
              <strong>{cnss.employeeCount}</strong> assuré(s) · Brut trimestre : <strong>{formatMillimesTnd(cnss.totalGrossQuarterMillimes, locale)}</strong> · Total CNSS : <strong>{formatMillimesTnd(cnss.totalCnssDueMillimes, locale)}</strong> · Échéance : <strong>{cnss.dueDate}</strong>
            </div>
            <div style={{ display: 'flex', gap: '8px' }}>
              <button
                type="button"
                disabled={!cnss.readyForSubmission}
                onClick={() => downloadTextFile(cnss.txtFileName, cnss.txtContent, 'text/plain')}
                style={{
                  background: cnss.readyForSubmission ? '#15803D' : '#94A3B8',
                  color: '#FFFFFF',
                  border: 'none',
                  borderRadius: '6px',
                  padding: '8px 14px',
                  fontWeight: 700,
                  fontSize: '0.82rem',
                  cursor: cnss.readyForSubmission ? 'pointer' : 'not-allowed',
                }}
              >
                ⬇ Télécharger DS CNSS (.txt)
              </button>
              <button
                type="button"
                disabled={!cnss.readyForSubmission}
                onClick={() => downloadTextFile(cnss.xmlFileName, cnss.xmlContent, 'application/xml')}
                style={{
                  background: cnss.readyForSubmission ? '#0F172A' : '#94A3B8',
                  color: '#FFFFFF',
                  border: 'none',
                  borderRadius: '6px',
                  padding: '8px 14px',
                  fontWeight: 700,
                  fontSize: '0.82rem',
                  cursor: cnss.readyForSubmission ? 'pointer' : 'not-allowed',
                }}
              >
                ⬇ Télécharger XML CNSS
              </button>
            </div>
          </div>
          {renderIssues(cnss.issues)}
          <div style={{ marginTop: '8px', fontSize: '0.75rem', color: '#64748B' }}>SHA-256 : <code>{cnss.sha256}</code></div>
        </div>
      )}
    </div>
  );
}
