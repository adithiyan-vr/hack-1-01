import React, { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react';
import { api } from '@/lib/api';
import { GlossaryEntry, SupportedLanguage } from '@/types/api';

interface PreferencesContextValue {
  language: SupportedLanguage;
  setLanguage: (lang: SupportedLanguage) => void;
  explainLikeNew: boolean;
  setExplainLikeNew: (val: boolean) => void;
  getCachedGlossary: (term: string) => Promise<GlossaryEntry>;
}

const LANG_KEY = 'signaldesk_lang_v1';
const NEW_KEY = 'signaldesk_explain_new_v1';

const PreferencesContext = createContext<PreferencesContextValue | null>(null);

export const PreferencesProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [language, setLanguageState] = useState<SupportedLanguage>(() => {
    if (typeof window === 'undefined') return 'en';
    const saved = localStorage.getItem(LANG_KEY);
    return saved === 'hi' || saved === 'ml' ? saved : 'en';
  });

  const [explainLikeNew, setExplainLikeNewState] = useState<boolean>(() => {
    if (typeof window === 'undefined') return false;
    return localStorage.getItem(NEW_KEY) === 'true';
  });

  const glossaryCacheRef = useRef<Map<string, GlossaryEntry>>(new Map());

  useEffect(() => {
    if (typeof document !== 'undefined') {
      document.documentElement.lang = language;
    }
  }, [language]);

  const setLanguage = useCallback((lang: SupportedLanguage) => {
    setLanguageState(lang);
    if (typeof window !== 'undefined') {
      localStorage.setItem(LANG_KEY, lang);
    }
  }, []);

  const setExplainLikeNew = useCallback((val: boolean) => {
    setExplainLikeNewState(val);
    if (typeof window !== 'undefined') {
      localStorage.setItem(NEW_KEY, String(val));
    }
  }, []);

  const getCachedGlossary = useCallback(
    async (term: string): Promise<GlossaryEntry> => {
      const cacheKey = `${term.trim().toLowerCase()}::${language}`;
      const hit = glossaryCacheRef.current.get(cacheKey);
      if (hit) return hit;

      const entry = await api.getGlossaryTerm(term, language);
      glossaryCacheRef.current.set(cacheKey, entry);
      return entry;
    },
    [language]
  );

  const value = useMemo(
    () => ({
      language,
      setLanguage,
      explainLikeNew,
      setExplainLikeNew,
      getCachedGlossary,
    }),
    [explainLikeNew, getCachedGlossary, language, setExplainLikeNew, setLanguage]
  );

  return <PreferencesContext.Provider value={value}>{children}</PreferencesContext.Provider>;
};

export function usePreferences(): PreferencesContextValue {
  const ctx = useContext(PreferencesContext);
  if (!ctx) {
    throw new Error('usePreferences must be used within a PreferencesProvider');
  }
  return ctx;
}

export function useOptionalPreferences(): PreferencesContextValue {
  const ctx = useContext(PreferencesContext);
  if (ctx) return ctx;
  return {
    language: 'en',
    setLanguage: () => {},
    explainLikeNew: false,
    setExplainLikeNew: () => {},
    getCachedGlossary: (term: string) => api.getGlossaryTerm(term, 'en'),
  };
}
