import React, { useEffect, useRef, useState } from 'react';
import { ArrowUp } from 'lucide-react';
import posthog from 'posthog-js';
import { usePet } from '../contexts/PetContext';
import { type PetState } from '../pets';
import { PetChatMessage, PetPromptGreeting, PetTypingIndicator } from './PetCompanion';
import { LlmGenerationOutput } from './LlmGenerationOutput';
import { type BuddyTurn } from '../hooks/useBuildBuddyChat';
import { type GenerationActivity, isGenerationActive } from '../hooks/useGenerationActivity';
import { isAgentGeneration } from '../utils/agentGeneration';
import { buildFailureMessage, isGuestLimitMessage } from '../utils/buildProgress';
import { BuddyCompletedBuilds } from './BuddyCompletedBuilds';
import { GenerationElapsedTime } from './GenerationElapsedTime';
import { MODEL_EDIT_INVITATION } from '../utils/buddyModelGreetings';
import { formatBuddyGreeting, pickBuddyGreeting, rememberBuddyGreeting } from '../utils/buddyGreetings';

export const BUDDY_SEEN_KEY = 'brickbuilder.build-buddy-seen';

function GenerationFailure({ error }: { error: unknown }) {
  const message = buildFailureMessage(error);
  return <>
    <p role="status">{message}</p>
    {isGuestLimitMessage(message) && <div className="pet-chat-actions">
      <a className="pet-chat-action" href="/login" onClick={() => {
        posthog.capture('guest_generation_limit_sign_in_clicked', { surface: 'pet_dialogue' });
      }}>Sign in to keep building</a>
    </div>}
  </>;
}

export function BuddyBuildMessages({ generationId, status }: { generationId: string; status: string }) {
  const active = isGenerationActive(status);
  return <div className="pet-build-messages">
    <LlmGenerationOutput generationId={generationId} active={active} status={status} />
  </div>;
}

interface DialogueModel { id: string; orderable: boolean }

/** Keep the actual action words bold without interpreting model text as markup. */
function emphasizeModelActions(text: string) {
  return text.split(/(\b(?:edit|order)\b)/gi).map((part, index) => /^(edit|order)$/i.test(part)
    ? <strong className="font-bold" key={index}>{part}</strong> : part);
}

function ModelGreeting({ state, model }: { state: PetState; model: DialogueModel }) {
  const action = model.orderable ? MODEL_EDIT_INVITATION : 'Tell me if you want to edit this model!';
  return <div className="pet-dialogue-turn pet-model-greeting">
    <PetPromptGreeting state={state} showPetSwitch={false}>{emphasizeModelActions(action)}</PetPromptGreeting>
  </div>;
}

export function BuildBuddyDialogue({ turns, generations, state, username, authLoading = false, onViewGeneration, selectedGenerationId, model, reasoningOnly = false, currentOnly = false, showModelGreeting = true, showOpeningMessage = false, showGenerationElapsedTime = true, errorMessage, currentMessage, welcomeMessage, landingWelcome = false, welcomeActions, onBackToWelcome, showBuildsScrollHint = false, children }: {
  turns: BuddyTurn[]; generations: GenerationActivity[]; state: PetState; username?: string | null; authLoading?: boolean;
  onViewGeneration?: (id: string) => void;
  selectedGenerationId?: string | null;
  model?: DialogueModel | null;
  reasoningOnly?: boolean;
  currentOnly?: boolean;
  showModelGreeting?: boolean;
  showOpeningMessage?: boolean;
  showGenerationElapsedTime?: boolean;
  errorMessage?: string | null;
  currentMessage?: React.ReactNode | ((greeting: string) => React.ReactNode);
  welcomeMessage?: string;
  landingWelcome?: boolean;
  welcomeActions?: React.ReactNode;
  onBackToWelcome?: () => void;
  showBuildsScrollHint?: boolean;
  children?: React.ReactNode;
}) {
  const { pet } = usePet();
  // A ready model starts a fresh conversation; keep only edits made after it opens.
  const [modelConversation, setModelConversation] = useState({ id: model?.id, start: model ? turns.length : 0 });
  if (modelConversation.id !== model?.id) {
    setModelConversation({ id: model?.id, start: model ? turns.length : 0 });
  }
  const visibleTurns = model ? turns.slice(modelConversation.start) : turns;
  const [returning] = useState(() => {
    try { return localStorage.getItem(BUDDY_SEEN_KEY) === 'true'; } catch { return false; }
  });
  const [welcome] = useState(pickBuddyGreeting);
  const greetingName = !authLoading && typeof username === 'string' ? username.trim().slice(0, 80) : '';
  useEffect(() => {
    try { localStorage.setItem(BUDDY_SEEN_KEY, 'true'); } catch { /* Chat also works without storage. */ }
    if (returning) rememberBuddyGreeting(welcome);
  }, [returning, welcome]);
  const log = useRef<HTMLDivElement>(null);
  const follow = useRef(true);
  const [hasContentAbove, setHasContentAbove] = useState(false);
  const pinModelGreeting = Boolean(showModelGreeting && model && visibleTurns.length === 0 && !reasoningOnly && !currentMessage);
  const restored = model ? [] : generations.filter(row => row.id === selectedGenerationId && isAgentGeneration(row.endpoint)
    && !turns.some(turn => turn.generationId === row.id));
  const latestTurn = visibleTurns.at(-1);
  const activeGeneration = generations.find(row => isGenerationActive(row.status)
    && (row.id === latestTurn?.generationId || row.id === selectedGenerationId));
  const greeting = returning ? formatBuddyGreeting(welcome, greetingName)
    : `Hi${greetingName ? `, ${greetingName}!` : '!'} I’m ${pet.name}. Tell me what to build!`;
  const landingGreeting = returning ? 'Hi! What would you like to do?'
    : `Hi! I’m ${pet.name}, your brick building buddy. What would you like to do?`;
  const buildsGreeting = returning ? `Welcome back${greetingName ? `, ${greetingName}` : ''}!`
    : `Hi${greetingName ? `, ${greetingName}` : ''}! I’m ${pet.name}.`;
  const resolvedCurrentMessage = typeof currentMessage === 'function' ? currentMessage(buildsGreeting) : currentMessage;
  // Admission failures must speak over a selected build or a suggestion prompt.
  const currentError = errorMessage || latestTurn?.error;
  const errorDialogue = currentError ? <PetChatMessage state="idle">
    <GenerationFailure error={currentError} />
    {onBackToWelcome && <div className="pet-chat-actions">
      <button type="button" className="pet-chat-action" onClick={onBackToWelcome}>Go back</button>
    </div>}
  </PetChatMessage> : null;
  const currentDialogue = errorDialogue ?? resolvedCurrentMessage ?? (activeGeneration && isAgentGeneration(activeGeneration.endpoint)
    ? <div key={activeGeneration.id}><BuddyBuildMessages generationId={activeGeneration.id} status={activeGeneration.status} />
      {showGenerationElapsedTime && <GenerationElapsedTime startedAt={activeGeneration.createdAt} />}</div>
    : activeGeneration ? <PetChatMessage state="building"><p>I’m getting your build ready.</p>
      {showGenerationElapsedTime && <GenerationElapsedTime startedAt={activeGeneration.createdAt} />}</PetChatMessage>
    : latestTurn ? <PetChatMessage state={state === 'building' ? 'building' : state === 'listening' || !latestTurn.reply ? 'listening' : 'idle'}>
      {latestTurn.error ? <GenerationFailure error={latestTurn.error} />
        : latestTurn.reply ? <p>{latestTurn.reply}</p> : <PetTypingIndicator />}
      {onBackToWelcome && <div className="pet-chat-actions">
        <button type="button" className="pet-chat-action" onClick={onBackToWelcome}>Go back</button>
      </div>}
    </PetChatMessage>
    : model && !reasoningOnly ? (showModelGreeting ? <ModelGreeting key={model.id} state={state} model={model} /> : null)
    : showOpeningMessage && selectedGenerationId ? <PetPromptGreeting state="listening" showPetSwitch={false}><PetTypingIndicator /></PetPromptGreeting>
    : <PetPromptGreeting state={state} showPetSwitch={false} actions={welcomeActions}>
      {landingWelcome ? landingGreeting : welcomeMessage ?? greeting}
    </PetPromptGreeting>);
  const showDialogue = !currentOnly || Boolean(currentDialogue);
  useEffect(() => {
    const element = log.current;
    if (!element) return;
    // Stream and email prompts can append nested messages independently of turns.
    const updateSpeaker = () => {
      const messages = element.querySelectorAll<HTMLElement>('.pet-greeting, .pet-chat-message:not(.pet-chat-message--user)');
      element.querySelectorAll('[data-current-buddy-message]').forEach(message => message.removeAttribute('data-current-buddy-message'));
      messages[messages.length - 1]?.setAttribute('data-current-buddy-message', 'true');
    };
    updateSpeaker();
    const observer = new MutationObserver(updateSpeaker);
    observer.observe(element, { childList: true, subtree: true });
    return () => observer.disconnect();
  }, [showDialogue]);
  useEffect(() => {
    const element = log.current;
    if (!element) return;
    if (model && visibleTurns.length === 1) follow.current = true;
    const scroll = () => {
      if (pinModelGreeting) { element.scrollTop = 0; return; }
      if (follow.current) element.scrollTop = element.scrollHeight;
      setHasContentAbove(element.scrollTop > 8);
    };
    scroll();
    const observer = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(scroll);
    observer?.observe(element);
    if (element.firstElementChild) observer?.observe(element.firstElementChild);
    return () => observer?.disconnect();
  }, [showDialogue, turns.length, generations.length, model?.id, pinModelGreeting, visibleTurns.length, showBuildsScrollHint]);
  if (!showDialogue) return null;
  return <div ref={log} className="pet-dialogue" role="log" aria-label="Build buddy conversation" aria-live="polite" aria-relevant="additions text"
    onScroll={event => { const el = event.currentTarget; follow.current = !showBuildsScrollHint && el.scrollHeight - el.scrollTop - el.clientHeight < 64; setHasContentAbove(el.scrollTop > 8); }}>
    <div className="pet-dialogue-content">
      {showBuildsScrollHint && hasContentAbove && <div className="pet-builds-scroll-hint">
        <button type="button" onClick={() => {
          posthog.capture('landing_builds_scroll_up_clicked', { surface: 'pet_dialogue' });
          follow.current = false;
          log.current?.scrollTo({ top: 0, behavior: window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ? 'instant' : 'smooth' });
        }}><ArrowUp size={14} aria-hidden="true" />Scroll up to see more builds</button>
      </div>}
      {currentOnly ? currentDialogue : <>
      {children}
      {reasoningOnly ? null : model ? (showModelGreeting ? <ModelGreeting key={model.id} state={state} model={model} /> : null)
        : selectedGenerationId ? <PetPromptGreeting state="listening" showPetSwitch={false}><PetTypingIndicator /></PetPromptGreeting>
        : <PetPromptGreeting state={state} showPetSwitch={false}>
        {landingWelcome ? landingGreeting : welcomeMessage ?? greeting}
      </PetPromptGreeting>}
      {!selectedGenerationId && !model && <BuddyCompletedBuilds onView={onViewGeneration} />}
      {restored.map(row => <div key={row.id} className="pet-dialogue-turn">
        <PetChatMessage user><p>{row.prompt || 'Image reference'}</p></PetChatMessage>
        <BuddyBuildMessages generationId={row.id} status={row.status} />
      </div>)}
      {visibleTurns.map(turn => {
        const generation = generations.find(row => row.id === turn.generationId);
        return <div key={turn.id} className="pet-dialogue-turn">
          <PetChatMessage user>
            {turn.imageUrl && <img className="pet-chat-reference" src={turn.imageUrl} alt={turn.imageName || 'Your reference image'} />}
            {turn.text && <p>{turn.text}</p>}
            {!turn.text && <p>{turn.imageName || 'Image reference'}</p>}
          </PetChatMessage>
          {turn.error ? <PetChatMessage><GenerationFailure error={turn.error} /></PetChatMessage>
            : <PetChatMessage state={turn.reply ? 'idle' : 'listening'}>
              {turn.reply ? <p>{turn.reply}</p> : <PetTypingIndicator />}
            </PetChatMessage>}
          {!turn.error && turn.generationId && (turn.method === 'llm' || turn.method === 'pip') && <BuddyBuildMessages
            generationId={turn.generationId} status={generation?.status || 'started'} />}
        </div>;
      })}
      </>}
    </div>
  </div>;
}
