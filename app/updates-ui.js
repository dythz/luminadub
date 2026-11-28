'use strict';
(function(){
  if(!window.luminadub?.checkUpdates)return;
  const button=document.createElement('button');button.type='button';button.className='button small';button.textContent='Atualizações';button.style.webkitAppRegion='no-drag';
  button.onclick=()=>window.luminadub.checkUpdates();
  const note=document.querySelector('.title-note');if(note)note.replaceWith(button);else document.querySelector('header').append(button);
  function show(state){button.disabled=['checking','downloading'].includes(state.phase);button.textContent=state.phase==='downloading'?'Baixando '+(state.percent||0)+'%':state.phase==='ready'?'Instalar atualização':state.phase==='available'?'Nova atualização':'Atualizações';}
  window.luminadub.onUpdateState(show);window.luminadub.getUpdateState().then(show).catch(()=>{});
})();
