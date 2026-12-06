'use client'

import { motion, Reorder } from 'framer-motion'
import { ChevronDown, ChevronUp, GripVertical, Settings2, X } from 'lucide-react'

export type StudioSettings = {
  outputMode: 'alongside' | 'directory'
  outputDir: string
  preserveStructure: boolean
  collisionPolicy: 'rename' | 'overwrite' | 'skip'
  enablePlugins: boolean
  enhancedPdf: boolean
  offlineOcr: boolean
  cleanHtml: boolean
  rules: string[]
  exiftoolPath: string
  autoSave: boolean
  compactForAi: boolean
}

type ToggleKey =
  | 'enhancedPdf'
  | 'offlineOcr'
  | 'cleanHtml'
  | 'autoSave'
  | 'compactForAi'
  | 'preserveStructure'
  | 'enablePlugins'

const toggleOptions: { key: ToggleKey; name: string; description: string }[] = [
  {
    key: 'enhancedPdf',
    name: 'Enhanced Layout PDF',
    description: 'PyMuPDF4LLM · headings, tables, spacing cleanup, and links',
  },
  {
    key: 'offlineOcr',
    name: 'Offline OCR',
    description: 'RapidOCR · scanned PDFs and image text extraction',
  },
  {
    key: 'cleanHtml',
    name: 'Clean Web / HTML Extraction',
    description: 'Strip navigation, footers, and boilerplate clutter',
  },
  {
    key: 'autoSave',
    name: 'Auto-save .md files',
    description: 'Write converted Markdown files to disk automatically',
  },
  {
    key: 'compactForAi',
    name: 'AI Token Compact Mode',
    description: 'Trim extra whitespace, table padding, and repeated boilerplate when combining',
  },
  {
    key: 'preserveStructure',
    name: 'Preserve folder structure',
    description: 'Mirror subfolder layout when exporting to a target folder',
  },
  {
    key: 'enablePlugins',
    name: 'Enable 3rd-party plugins',
    description: 'Load any installed markitdown.plugin extensions',
  },
]

const policyChoices: { label: string; value: StudioSettings['collisionPolicy'] }[] = [
  { label: 'Rename', value: 'rename' },
  { label: 'Overwrite', value: 'overwrite' },
  { label: 'Skip', value: 'skip' },
]

export function SettingsPanel({
  settings,
  onUpdate,
  close,
}: {
  settings: StudioSettings
  onUpdate: (patch: Partial<StudioSettings>) => void
  close: () => void
}) {
  const rules = settings.rules

  function move(index: number, direction: number) {
    const next = [...rules]
    const target = index + direction
    if (target < 0 || target >= next.length) return
    ;[next[index], next[target]] = [next[target], next[index]]
    onUpdate({ rules: next })
  }

  return (
    <motion.div
      className="modal-backdrop drawer-backdrop"
      initial={{ opacity: 0 }}
      animate={{ opacity: 1 }}
      exit={{ opacity: 0 }}
      onClick={close}
    >
      <motion.aside
        className="settings-drawer"
        role="dialog"
        aria-modal="true"
        aria-labelledby="settings-title"
        initial={{ x: '100%' }}
        animate={{ x: 0 }}
        exit={{ x: '100%' }}
        transition={{ type: 'spring', damping: 30, stiffness: 300 }}
        onClick={(e) => e.stopPropagation()}
      >
        <div className="drawer-header">
          <div>
            <div className="section-kicker">MAKE IT YOURS</div>
            <h2 id="settings-title">Settings</h2>
            <p>Fine-tune your conversion workflow and engine priority.</p>
          </div>
          <button className="modal-close" onClick={close} aria-label="Close settings">
            <X size={20} />
          </button>
        </div>

        <div className="drawer-content">
          <div className="drawer-section-title">
            <Settings2 size={16} /> CONVERSION OPTIONS
          </div>
          <div className="settings-list">
            {toggleOptions.map((opt) => {
              const isOn = settings[opt.key]
              return (
                <div className="setting-row" key={opt.key}>
                  <div>
                    <strong>{opt.name}</strong>
                    <p>{opt.description}</p>
                  </div>
                  <button
                    className={`switch ${isOn ? 'on' : ''}`}
                    role="switch"
                    aria-checked={isOn}
                    aria-label={opt.name}
                    onClick={() => onUpdate({ [opt.key]: !isOn })}
                  >
                    <span />
                  </button>
                </div>
              )
            })}
          </div>

          <div className="drawer-section">
            <h3>File collision policy</h3>
            <p>When a destination .md file with the same name already exists.</p>
            <div className="policy-tabs">
              {policyChoices.map((choice) => (
                <button
                  key={choice.value}
                  className={settings.collisionPolicy === choice.value ? 'active' : ''}
                  aria-pressed={settings.collisionPolicy === choice.value}
                  onClick={() => onUpdate({ collisionPolicy: choice.value })}
                >
                  {choice.label}
                </button>
              ))}
            </div>
          </div>

          <div className="drawer-section">
            <h3>Conversion priority</h3>
            <p>Drag to reorder converter precedence. Engines at the top run first.</p>
            <Reorder.Group
              axis="y"
              values={rules}
              onReorder={(nextRules) => onUpdate({ rules: nextRules })}
              className="rules-list"
            >
              {rules.map((rule, index) => (
                <Reorder.Item value={rule} key={rule} className="rule">
                  <GripVertical size={17} />
                  <span>{rule}</span>
                  <div>
                    <button
                      onClick={() => move(index, -1)}
                      disabled={index === 0}
                      aria-label={`Move ${rule} up`}
                    >
                      <ChevronUp size={16} />
                    </button>
                    <button
                      onClick={() => move(index, 1)}
                      disabled={index === rules.length - 1}
                      aria-label={`Move ${rule} down`}
                    >
                      <ChevronDown size={16} />
                    </button>
                  </div>
                </Reorder.Item>
              ))}
            </Reorder.Group>
          </div>

          <p className="settings-disclaimer">
            Changes apply immediately to MarkItDown Studio and are saved locally.
          </p>
        </div>

        <div className="drawer-footer">
          <button className="primary-button" onClick={close}>
            Done
          </button>
        </div>
      </motion.aside>
    </motion.div>
  )
}
