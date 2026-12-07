import React from 'react';
import { Link } from 'react-router-dom';
import posthog from 'posthog-js';
import { BrickBuilderWordmark } from '../components/BrickBuilderWordmark';
import { LegoDesignCallout } from '../components/LegoDesignCallout';
import { ProfileMenu } from '../components/ProfileMenu';
import { SEO } from '../components/SEO';
import { SiteFooter } from '../components/SiteFooter';
import { VoxelWorkbench } from '../components/VoxelWorkbench';
import { VOXEL_TOOLS, type VoxelTool } from '../voxelTools';

export default function VoxelToolPage({ tool }: { tool: VoxelTool }) {
  const mesh = tool.input === 'glb' || tool.input === 'obj';
  const url = 'https://brickbuilder.ai' + tool.path;
  const questions = [
    mesh ? { question: 'Which mesh can I upload?', answer: tool.input === 'glb'
      ? 'Upload a self-contained binary glTF (.glb) file up to 50 MB. Embedded textures and vertex colors supply the voxel colors.'
      : 'Upload a standalone Wavefront OBJ file up to 50 MB. Vertex colors are supported. For external materials and textures, export a self-contained GLB instead.' }
      : { question: 'Which voxel files can I open?', answer: 'Open a single-model MagicaVoxel (.vox) file or a text XYZRGB file with one x y z red green blue row per voxel. Use a file up to 4 MB, with up to 100,000 voxels in a grid of 65 cells per side.' },
    mesh ? { question: 'How does voxel resolution affect the model?', answer: 'Choose 8 to 64 before voxelizing. Higher settings capture finer surface details and produce more voxels to edit.' }
      : { question: 'How do I edit a voxel model?', answer: 'Select, paint, add or remove cells in the 3D editor. Undo and redo let you try changes before exporting or converting.' },
    { question: 'Can I export my edited voxels?', answer: 'Choose VOX for a MagicaVoxel file with up to 255 palette colors or XYZRGB for integer coordinates and full RGB colors. Export uses the current edits.' },
    { question: 'How do I turn the voxels into LEGO bricks?', answer: 'Select Convert to LEGO to send the current grid to BrickBuilder’s brick optimizer. Preview the build here or open it to view the parts list. Your voxel grid stays available for further edits.' },
  ];
  const data = [
    { '@context': 'https://schema.org', '@type': 'WebApplication', name: tool.name, url, description: tool.description, applicationCategory: 'DesignApplication', operatingSystem: 'Web browser' },
    { '@context': 'https://schema.org', '@type': 'FAQPage', mainEntity: questions.map(({question, answer}) => ({ '@type':'Question', name:question, acceptedAnswer:{ '@type':'Answer', text:answer } })) },
  ];
  return <div className="min-h-screen bg-white text-slate-900">
    <SEO title={tool.name + (tool.path === '/voxel' ? ' | Online Voxel Editor' : ' Converter') + ' | BrickBuilder AI'} description={tool.description} url={url} structuredData={data} />
    <div className="mx-auto w-full max-w-5xl px-4 py-6 sm:px-8">
      <header className="flex items-center justify-between"><Link to="/" aria-label="BrickBuilder AI home" className="flex items-center gap-2"><img src="/brickbuilder-logo.PNG" alt="" width="32" height="32"/><BrickBuilderWordmark className="text-sm font-extrabold"/></Link><ProfileMenu/></header>
      <main className="py-8 sm:py-12"><h1 className="text-4xl font-extrabold tracking-tight sm:text-5xl">{tool.name}</h1>
        <p className="mt-4 max-w-2xl text-lg leading-7 text-slate-600">{tool.description}</p>
        <VoxelWorkbench tool={tool} />
        <LegoDesignCallout page={tool.path}/>
        <section className="mt-10"><h2 className="text-2xl font-bold">{tool.name} FAQ</h2>
          {questions.map(({question,answer}) => <div className="mt-5" key={question}><h3 className="font-semibold">{question}</h3><p className="mt-1 text-slate-600">{answer}</p></div>)}</section>
        <nav aria-label="Related voxel tools" className="mt-8 flex flex-wrap gap-4">{VOXEL_TOOLS.filter(other => other.path !== tool.path).map(other =>
          <Link key={other.path} to={other.path} className="font-semibold text-red-700 underline" onClick={() => posthog.capture('voxel_tool_link_clicked',{ page:tool.path,destination:other.path })}>{other.name}</Link>)}</nav>
      </main><SiteFooter designLinkAbove /></div>
  </div>;
}
