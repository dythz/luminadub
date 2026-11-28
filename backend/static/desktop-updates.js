(function(){
    if(!window.luminadub||!window.luminadub.checkUpdates)return;
    var button=document.createElement('button');button.type='button';button.className='desktop-update-button';button.textContent='Atualizações';button.setAttribute('aria-label','Verificar atualizações do aplicativo');
    document.getElementById('processingSettings').after(button);
    button.onclick=function(){window.luminadub.checkUpdates().catch(function(){toast('Não foi possível verificar a atualização.','err')})};
    function show(state){button.disabled=['checking','downloading'].includes(state.phase);button.textContent=state.phase==='downloading'?'Baixando '+(state.percent||0)+'%':state.phase==='ready'?'Instalar atualização':state.phase==='available'?'Nova atualização':'Atualizações';}
    window.luminadub.onUpdateState(show);window.luminadub.getUpdateState().then(show).catch(function(){});
})();
