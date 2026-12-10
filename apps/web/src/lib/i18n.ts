import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { api } from '@/lib/api';
import { useOptionalPreferences } from '@/lib/preferences';
import { SupportedLanguage } from '@/types/api';

const TRANSLATIONS: Record<SupportedLanguage, Record<string, string>> = {
  en: {
    'nav.dashboard': 'Dashboard',
    'nav.research': 'Research Desk',
    'nav.debate': 'Debate Room',
    'nav.shield': 'Shield & Shock Lab',
    'nav.forecasts': 'Forecast Centre',
    'nav.evidence': 'Evidence Explorer',
    'nav.portfolio': 'Paper Portfolio',
    'nav.risk': 'Risk Centre',
    'nav.uikit': 'UI Kit & SSE Demo',
    'nav.signOut': 'Sign out',
    'nav.short.dashboard': 'Home',
    'nav.short.research': 'Research',
    'nav.short.debate': 'Debate',
    'nav.short.shield': 'Shield',
    'nav.short.forecasts': 'Forecasts',
    'nav.short.evidence': 'Evidence',
    'nav.short.portfolio': 'Portfolio',
    'nav.short.risk': 'Risk',
    'market.open': 'MARKET OPEN',
    'market.closed': 'MARKET CLOSED',
    'search.placeholder': 'Search NIFTY 50, ticker, or alias (e.g. "A03", "HDFC")',
    'mode.mocks': 'Mocks On',
    'mode.live': 'Live API',
    'disclaimer.main': 'Education, not investment advice. Not SEBI-registered advice. Paper trades only.',
    'disclaimer.holidayNote': 'NSE regular hours 09:15–15:30 IST (Mon–Fri); public holidays are not tracked.',
    'common.refresh': 'Refresh',
    'common.refreshing': 'Refreshing...',
    'common.autoRefresh': 'Auto-refreshes every 60s',
    'common.explainTitle': 'Plain-Language Explainer',
    'common.explainSubtitle': 'Numbers are preserved strictly from verified data.',
    'common.explainToggleOn': "Explain like I'm new: ON",
    'common.explainToggleOff': "Explain like I'm new",
    'common.jargonSimplified': 'Jargon simplified',
    'dash.eyebrow': 'Indian Equity Research Desk',
    'dash.welcome': 'Welcome back,',
    'dash.portfolio': 'Paper Portfolio',
    'dash.citationScore': 'Latest Citation Score',
    'dash.movers': 'NIFTY 50 Movers',
    'dash.news': 'Recent Market News',
    'dash.activity': 'AI Activity Feed',
    'dash.gainers': 'Gainers',
    'dash.losers': 'Losers',
    'research.eyebrow': 'AI Research Desk',
    'research.title': 'Company Research & Citations',
    'research.runStream': 'Run Live Research Report',
    'research.stopStream': 'Stop Stream',
    'research.statements': 'Key Financial Statements',
    'research.reportTitle': 'Verified Research Report',
    'research.news': 'Recent Company & Sector News',
    'debate.eyebrow': 'Multi-Agent Adversarial Reasoning',
    'debate.title': 'Multi-Agent Debate Room',
    'debate.launch': 'Launch 2-Round Debate',
    'debate.stop': 'Stop Stream',
    'debate.verdict': 'Judge Verdict',
    'debate.history': 'Saved Debate History',
    'shield.eyebrow': 'Adversarial Defense & Macro Stress',
    'shield.title': 'Shield & Market Shock Lab',
    'shield.tabShock': 'Market Shock Lab',
    'shield.tabShield': 'Shield Scanner',
    'shield.runShock': 'Run Shock Simulation',
    'shield.quarantine': 'Quarantine Log (flagged_items)',
    'forecast.eyebrow': '20-Trading-Day Outperformance Probabilities',
    'forecast.title': 'AI Forecast Centre',
    'forecast.generate': 'Generate Model Forecast',
    'forecast.brier': 'Model Brier Score',
    'forecast.baseBrier': 'Base-Rate Brier',
    'forecast.logLoss': 'Log Loss',
    'forecast.reliability': 'Reliability Diagram (Calibration Curve)',
    'evidence.eyebrow': 'Citation Verification Audit',
    'evidence.title': 'Evidence Explorer',
    'evidence.accuracy': 'Citation Accuracy',
    'evidence.verified': 'Verified Claims',
    'evidence.unverified': 'Unverified Claims',
    'portfolio.eyebrow': 'Simulated Paper Portfolio',
    'portfolio.title': 'Smart Paper Portfolio',
    'portfolio.aiBuild': 'Build for Me (AI Proposal)',
    'portfolio.holdings': 'Current Paper Holdings',
    'portfolio.submitBuy': 'Submit Paper BUY',
    'risk.eyebrow': 'Deterministic Risk Analytics',
    'risk.title': 'Risk Analysis Centre',
    'risk.maxDrawdown': 'Max Drawdown',
    'risk.annVol': 'Annualized Vol',
    'risk.beta': 'Portfolio Beta',
    'risk.hhi': 'HHI Concentration',
    'risk.divScore': 'Diversification Score',
    'risk.runStress': 'Run Stress Test',
    'risk.replayTitle': 'Feb–Mar 2020 Historical Replay',
  },
  hi: {
    'nav.dashboard': 'डैशबोर्ड',
    'nav.research': 'रिसर्च डेस्क',
    'nav.debate': 'डिबेट रूम',
    'nav.shield': 'शील्ड और शॉक लैब',
    'nav.forecasts': 'पूर्वानुमान केंद्र',
    'nav.evidence': 'साक्ष्य एक्सप्लोरर',
    'nav.portfolio': 'पेपर पोर्टफोलियो',
    'nav.risk': 'जोखिम केंद्र',
    'nav.uikit': 'UI किट और SSE डेमो',
    'nav.signOut': 'साइन आउट',
    'nav.short.dashboard': 'होम',
    'nav.short.research': 'रिसर्च',
    'nav.short.debate': 'डिबेट',
    'nav.short.shield': 'शील्ड',
    'nav.short.forecasts': 'अनुमान',
    'nav.short.evidence': 'साक्ष्य',
    'nav.short.portfolio': 'पोर्टफोलियो',
    'nav.short.risk': 'जोखिम',
    'market.open': 'बाजार खुला है',
    'market.closed': 'बाजार बंद है',
    'search.placeholder': 'NIFTY 50, टिकर या कोड खोजें (जैसे "A03", "HDFC")',
    'mode.mocks': 'मॉक डेटा',
    'mode.live': 'लाइव API',
    'disclaimer.main': 'यह केवल शैक्षिक जानकारी है, निवेश सलाह नहीं। SEBI-पंजीकृत सलाह नहीं। केवल पेपर ट्रेड।',
    'disclaimer.holidayNote': 'NSE नियमित समय 09:15–15:30 IST (सोम–शुक्र); सार्वजनिक अवकाश शामिल नहीं।',
    'common.refresh': 'रीफ्रेश करें',
    'common.refreshing': 'अपडेट हो रहा है...',
    'common.autoRefresh': 'हर 60 सेकंड में ऑटो-अपडेट',
    'common.explainTitle': 'सरल भाषा व्याख्याकार',
    'common.explainSubtitle': 'सत्यापित डेटा से सभी संख्याएँ बिल्कुल समान रखी गई हैं।',
    'common.explainToggleOn': "Explain like I'm new: चालू",
    'common.explainToggleOff': "Explain like I'm new",
    'common.jargonSimplified': 'सरल भाषा में रूपांतरित',
    'dash.eyebrow': 'भारतीय इक्विटी रिसर्च डेस्क',
    'dash.welcome': 'वापसी पर स्वागत है,',
    'dash.portfolio': 'पेपर पोर्टफोलियो',
    'dash.citationScore': 'नवीनतम उद्धरण स्कोर',
    'dash.movers': 'NIFTY 50 प्रमुख शेयर',
    'dash.news': 'ताज़ा बाजार समाचार',
    'dash.activity': 'AI गतिविधि फ़ीड',
    'dash.gainers': 'बढ़त वाले',
    'dash.losers': 'गिरावट वाले',
    'research.eyebrow': 'AI रिसर्च डेस्क',
    'research.title': 'कंपनी रिसर्च और साक्ष्य',
    'research.runStream': 'लाइव रिसर्च रिपोर्ट चलाएँ',
    'research.stopStream': 'स्ट्रीम रोकें',
    'research.statements': 'मुख्य वित्तीय विवरण',
    'research.reportTitle': 'सत्यापित रिसर्च रिपोर्ट',
    'research.news': 'कंपनी और सेक्टर समाचार',
    'debate.eyebrow': 'मल्टी-एजेंट तर्क विश्लेषण',
    'debate.title': 'मल्टी-एजेंट डिबेट रूम',
    'debate.launch': '2-राउंड डिबेट शुरू करें',
    'debate.stop': 'स्ट्रीम रोकें',
    'debate.verdict': 'जज का निर्णय',
    'debate.history': 'सहेजा गया डिबेट इतिहास',
    'shield.eyebrow': 'भ्रामक सूचना सुरक्षा और मैक्रो शॉक',
    'shield.title': 'शील्ड और मार्केट शॉक लैब',
    'shield.tabShock': 'मार्केट शॉक लैब',
    'shield.tabShield': 'शील्ड स्कैनर',
    'shield.runShock': 'शॉक सिमुलेशन चलाएँ',
    'shield.quarantine': 'क्वारंटीन लॉग (flagged_items)',
    'forecast.eyebrow': '20-ट्रेडिंग-दिन बेहतर प्रदर्शन संभावना',
    'forecast.title': 'AI पूर्वानुमान केंद्र',
    'forecast.generate': 'मॉडल पूर्वानुमान बनाएँ',
    'forecast.brier': 'मॉडल ब्रायर स्कोर',
    'forecast.baseBrier': 'बेस-रेट ब्रायर',
    'forecast.logLoss': 'लॉग लॉस',
    'forecast.reliability': 'विश्वसनीयता आरेख (कैलिब्रेशन)',
    'evidence.eyebrow': 'उद्धरण सत्यापन ऑडिट',
    'evidence.title': 'साक्ष्य एक्सप्लोरर',
    'evidence.accuracy': 'उद्धरण सटीकता',
    'evidence.verified': 'सत्यापित दावे',
    'evidence.unverified': 'असत्यापित दावे',
    'portfolio.eyebrow': 'सिमुलेटेड पेपर पोर्टफोलियो',
    'portfolio.title': 'स्मार्ट पेपर पोर्टफोलियो',
    'portfolio.aiBuild': 'AI पोर्टफोलियो सुझाव बनाएँ',
    'portfolio.holdings': 'वर्तमान पेपर होल्डिंग्स',
    'portfolio.submitBuy': 'पेपर BUY ऑर्डर भेजें',
    'risk.eyebrow': 'नियतात्मक जोखिम विश्लेषण',
    'risk.title': 'जोखिम विश्लेषण केंद्र',
    'risk.maxDrawdown': 'अधिकतम गिरावट (Drawdown)',
    'risk.annVol': 'वार्षिक अस्थिरता',
    'risk.beta': 'पोर्टफोलियो बीटा',
    'risk.hhi': 'HHI एकाग्रता',
    'risk.divScore': 'विविधीकरण स्कोर',
    'risk.runStress': 'स्ट्रेस टेस्ट चलाएँ',
    'risk.replayTitle': 'फरवरी–मार्च 2020 ऐतिहासिक रीप्ले',
  },
  ml: {
    'nav.dashboard': 'ഡാഷ്‌ബോർഡ്',
    'nav.research': 'റിസർച്ച് ഡെസ്ക്',
    'nav.debate': 'ഡിബേറ്റ് റൂം',
    'nav.shield': 'ഷീൽഡ് & ഷോക്ക് ലാബ്',
    'nav.forecasts': 'പ്രവചന കേന്ദ്രം',
    'nav.evidence': 'തെളിവ് എക്സ്പ്ലോറർ',
    'nav.portfolio': 'പേപ്പർ പോർട്ട്‌ഫോളിയോ',
    'nav.risk': 'റിസ്ക് സെന്റർ',
    'nav.uikit': 'UI കിറ്റ് & SSE ഡെമോ',
    'nav.signOut': 'സൈൻ ഔട്ട്',
    'nav.short.dashboard': 'ഹോം',
    'nav.short.research': 'റിസർച്ച്',
    'nav.short.debate': 'ഡിബേറ്റ്',
    'nav.short.shield': 'ഷീൽഡ്',
    'nav.short.forecasts': 'പ്രവചനം',
    'nav.short.evidence': 'തെളിവ്',
    'nav.short.portfolio': 'പോർട്ട്‌ഫോളിയോ',
    'nav.short.risk': 'റിസ്ക്',
    'market.open': 'വിപണി തുറന്നിരിക്കുന്നു',
    'market.closed': 'വിപണി അടച്ചിരിക്കുന്നു',
    'search.placeholder': 'NIFTY 50, ടിക്കർ അല്ലെങ്കിൽ കോഡ് തിരയുക (ഉദാ. "A03", "HDFC")',
    'mode.mocks': 'മോക്ക് ഡാറ്റ',
    'mode.live': 'ലൈവ് API',
    'disclaimer.main': 'വിദ്യാഭ്യാസ ആവശ്യങ്ങൾക്ക് മാത്രം, നിക്ഷേപ ഉപദേശമല്ല. SEBI രജിസ്റ്റർ ചെയ്ത ഉപദേശമല്ല. പേപ്പർ ട്രേഡുകൾ മാത്രം.',
    'disclaimer.holidayNote': 'NSE സമയം 09:15–15:30 IST (തിങ്കൾ–വെള്ളി); അവധി ദിവസങ്ങൾ ഉൾപ്പെടുത്തിയിട്ടില്ല.',
    'common.refresh': 'പുതുക്കുക',
    'common.refreshing': 'പുതുക്കുന്നു...',
    'common.autoRefresh': 'ഓരോ 60 സെക്കൻഡിലും പുതുക്കും',
    'common.explainTitle': 'ലളിത ഭാഷാ വിശദീകരണം',
    'common.explainSubtitle': 'സ്ഥിരീകരിച്ച ഡാറ്റയിലെ എല്ലാ സംഖ്യകളും കൃത്യമായി നിലനിർത്തുന്നു.',
    'common.explainToggleOn': "Explain like I'm new: ഓൺ",
    'common.explainToggleOff': "Explain like I'm new",
    'common.jargonSimplified': 'ലളിതമാക്കിയത്',
    'dash.eyebrow': 'ഇന്ത്യൻ ഇക്വിറ്റി റിസർച്ച് ഡെസ്ക്',
    'dash.welcome': 'തിരികെ സ്വാഗതം,',
    'dash.portfolio': 'പേപ്പർ പോർട്ട്‌ഫോളിയോ',
    'dash.citationScore': 'ഏറ്റവും പുതിയ സൈറ്റേഷൻ സ്കോർ',
    'dash.movers': 'NIFTY 50 പ്രധാന ഓഹരികൾ',
    'dash.news': 'ഏറ്റവും പുതിയ വിപണി വാർത്തകൾ',
    'dash.activity': 'AI പ്രവർത്തന ഫീഡ്',
    'dash.gainers': 'നേട്ടമുണ്ടാക്കിയവർ',
    'dash.losers': 'നഷ്ടം നേരിട്ടവർ',
    'research.eyebrow': 'AI റിസർച്ച് ഡെസ്ക്',
    'research.title': 'കമ്പനി റിസർച്ചും തെളിവുകളും',
    'research.runStream': 'ലൈവ് റിസർച്ച് റിപ്പോർട്ട് പ്രവർത്തിപ്പിക്കുക',
    'research.stopStream': 'സ്ട്രീം നിർത്തുക',
    'research.statements': 'പ്രധാന സാമ്പത്തിക കണക്കുകൾ',
    'research.reportTitle': 'സ്ഥിരീകരിച്ച റിസർച്ച് റിപ്പോർട്ട്',
    'research.news': 'കമ്പനി, സെക്ടർ വാർത്തകൾ',
    'debate.eyebrow': 'മൾട്ടി-ഏജന്റ് സംവാദ വിശകലനം',
    'debate.title': 'മൾട്ടി-ഏജന്റ് ഡിബേറ്റ് റൂം',
    'debate.launch': '2-റൗണ്ട് ഡിബേറ്റ് ആരംഭിക്കുക',
    'debate.stop': 'സ്ട്രീം നിർത്തുക',
    'debate.verdict': 'ജഡ്ജിയുടെ വിധി',
    'debate.history': 'സംരക്ഷിച്ച ഡിബേറ്റ് ചരിത്രം',
    'shield.eyebrow': 'വ്യാജവാർത്ത പ്രതിരോധവും മാക്രോ ഷോക്കും',
    'shield.title': 'ഷീൽഡ് & മാർക്കറ്റ് ഷോക്ക് ലാബ്',
    'shield.tabShock': 'മാർക്കറ്റ് ഷോക്ക് ലാബ്',
    'shield.tabShield': 'ഷീൽഡ് സ്കാനർ',
    'shield.runShock': 'ഷോക്ക് സിമുലേഷൻ നടത്തുക',
    'shield.quarantine': 'ക്വാറന്റൈൻ ലോഗ് (flagged_items)',
    'forecast.eyebrow': '20-വ്യാപാര ദിന പ്രകടന സാധ്യതകൾ',
    'forecast.title': 'AI പ്രവചന കേന്ദ്രം',
    'forecast.generate': 'മോഡൽ പ്രവചനം സൃഷ്ടിക്കുക',
    'forecast.brier': 'മോഡൽ ബ്രയർ സ്കോർ',
    'forecast.baseBrier': 'ബേസ്-റേറ്റ് ബ്രയർ',
    'forecast.logLoss': 'ലോഗ് ലോസ്',
    'forecast.reliability': 'വിശ്വാസ്യത ഡയഗ്രം (കാലിബ്രേഷൻ)',
    'evidence.eyebrow': 'സൈറ്റേഷൻ സ്ഥിരീകരണ ഓഡിറ്റ്',
    'evidence.title': 'തെളിവ് എക്സ്പ്ലോറർ',
    'evidence.accuracy': 'സൈറ്റേഷൻ കൃത്യത',
    'evidence.verified': 'സ്ഥിരീകരിച്ച അവകാശവാദങ്ങൾ',
    'evidence.unverified': 'സ്ഥിരീകരിക്കാത്ത അവകാശവാദങ്ങൾ',
    'portfolio.eyebrow': 'സിമുലേറ്റഡ് പേപ്പർ പോർട്ട്‌ഫോളിയോ',
    'portfolio.title': 'സ്മാർട്ട് പേപ്പർ പോർട്ട്‌ഫോളിയോ',
    'portfolio.aiBuild': 'AI നിർദ്ദേശം സൃഷ്ടിക്കുക',
    'portfolio.holdings': 'നിലവിലെ പേപ്പർ ഹോൾഡിംഗുകൾ',
    'portfolio.submitBuy': 'പേപ്പർ BUY നൽകുക',
    'risk.eyebrow': 'നിർണ്ണായക റിസ്ക് അനലിറ്റിക്സ്',
    'risk.title': 'റിസ്ക് അനാലിസിസ് സെന്റർ',
    'risk.maxDrawdown': 'പരമാവധി ഇടിവ് (Drawdown)',
    'risk.annVol': 'വാർഷിക ചാഞ്ചാട്ടം',
    'risk.beta': 'പോർട്ട്‌ഫോളിയോ ബീറ്റ',
    'risk.hhi': 'HHI കേന്ദ്രീകരണം',
    'risk.divScore': 'വൈവിധ്യവൽക്കരണ സ്കോർ',
    'risk.runStress': 'സ്ട്രെസ് ടെസ്റ്റ് നടത്തുക',
    'risk.replayTitle': 'ഫെബ്രുവരി–മാർച്ച് 2020 ചരിത്ര റീപ്ലേ',
  },
};

export function translateKey(lang: SupportedLanguage, key: string, fallback?: string): string {
  return TRANSLATIONS[lang]?.[key] ?? TRANSLATIONS.en[key] ?? fallback ?? key;
}

export function useT() {
  const { language, setLanguage } = useOptionalPreferences();
  const t = useCallback(
    (key: string, fallback?: string) => translateKey(language, key, fallback),
    [language]
  );
  return { t, language, setLanguage };
}

const dynamicTranslationCache = new Map<string, string>();

/**
 * Batch-translates an array of dynamic API/mock strings whenever language is 'hi' or 'ml'.
 * Returns original English strings immediately when language === 'en'.
 */
export function useTranslatedMap(texts: Array<string | null | undefined>) {
  const { language } = useOptionalPreferences();
  const [mapState, setMapState] = useState<Record<string, string>>({});
  const inFlightRef = useRef<Set<string>>(new Set());

  const cleanList = useMemo(() => {
    const uniq: string[] = [];
    const seen = new Set<string>();
    for (const item of texts) {
      const s = (item || '').trim();
      if (s && !seen.has(s)) {
        seen.add(s);
        uniq.push(s);
      }
    }
    return uniq;
  }, [texts.join('\u0001')]);

  useEffect(() => {
    if (language === 'en' || cleanList.length === 0) {
      return;
    }

    const immediate: Record<string, string> = {};
    const missing: string[] = [];

    for (const s of cleanList) {
      const ck = `${language}::${s}`;
      const hit = dynamicTranslationCache.get(ck);
      if (hit) {
        immediate[ck] = hit;
      } else if (!inFlightRef.current.has(ck)) {
        missing.push(s);
      }
    }

    if (Object.keys(immediate).length > 0) {
      setMapState((prev) => ({ ...prev, ...immediate }));
    }

    if (missing.length === 0) return;

    let active = true;
    const keysToMark = missing.map((s) => `${language}::${s}`);
    keysToMark.forEach((k) => inFlightRef.current.add(k));

    void api
      .explainBatch(missing, language)
      .then((translated) => {
        if (!active) return;
        const updates: Record<string, string> = {};
        missing.forEach((orig, idx) => {
          const ck = `${language}::${orig}`;
          const val = (translated[idx] || orig).trim();
          dynamicTranslationCache.set(ck, val);
          updates[ck] = val;
        });
        setMapState((prev) => ({ ...prev, ...updates }));
      })
      .catch(() => {
        // Keep English originals silently if translation fails
      })
      .finally(() => {
        keysToMark.forEach((k) => inFlightRef.current.delete(k));
      });

    return () => {
      active = false;
    };
  }, [cleanList, language]);

  const tr = useCallback(
    (text?: string | null): string => {
      const s = (text || '').trim();
      if (!s || language === 'en') return text || '';
      const ck = `${language}::${s}`;
      return mapState[ck] ?? dynamicTranslationCache.get(ck) ?? s;
    },
    [language, mapState]
  );

  return { tr, language };
}
