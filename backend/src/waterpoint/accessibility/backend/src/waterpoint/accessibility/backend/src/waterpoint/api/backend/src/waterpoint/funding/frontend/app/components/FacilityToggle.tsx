import React, { useState } from 'react';

interface FacilityToggleProps {
  activeLayer: 'healthcare' | 'education';
  onToggle: (layer: 'healthcare' | 'education') => void;
}

export default function FacilityToggle({ activeLayer, onToggle }: FacilityToggleProps) {
  return (
    <div className="absolute top-4 left-4 z-10 bg-gray-900 text-white p-1 rounded-lg flex space-x-1 shadow-lg">
      <button
        onClick={() => onToggle('healthcare')}
        className={`px-4 py-2 rounded-md text-sm font-medium transition-colors ${
          activeLayer === 'healthcare' ? 'bg-blue-600 text-white' : 'text-gray-400 hover:text-white'
        }`}
      >
        Healthcare
      </button>
      <button
        onClick={() => onToggle('education')}
        className={`px-4 py-2 rounded-md text-sm font-medium transition-colors ${
          activeLayer === 'education' ? 'bg-emerald-600 text-white' : 'text-gray-400 hover:text-white'
        }`}
      >
        Education & Youth
      </button>
    </div>
  );
}
