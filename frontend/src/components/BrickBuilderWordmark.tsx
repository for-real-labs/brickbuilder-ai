import React from 'react';

export function BrickBuilderWordmark({ className = '' }: { className?: string }) {
  return (
    <span className={`whitespace-nowrap ${className}`}>
      <span className="text-[#ff4b4b]">BRICK</span><span className="text-slate-900">BUILDER</span>{' '}
      <span className="text-[#ff4b4b]">AI</span>
    </span>
  );
}
