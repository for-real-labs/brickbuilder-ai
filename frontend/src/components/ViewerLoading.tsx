import React from 'react';

export function ViewerLoading({ label = 'Loading 3D model' }: { label?: string }) {
  return (
    <div role="status" aria-label={label} className="absolute inset-0 z-10 flex items-center justify-center bg-white/90">
      <span aria-hidden="true" className="h-8 w-8 animate-spin rounded-full border-[3px] border-gray-300 border-t-black motion-reduce:animate-none" />
    </div>
  );
}
