'use strict';
window.updateDialogReady=(async()=>{
  const data=await window.updateDialog.get();
  document.body.classList.toggle('error',data.type==='error');
  document.getElementById('title').textContent=data.title;
  document.getElementById('message').textContent=data.message;
  document.getElementById('detail').textContent=data.detail;
  if(data.type==='error'){
    document.querySelector('.update-icon').textContent='!';document.getElementById('eyebrow').textContent='VAMOS TENTAR DE NOVO';
  }
  const answer=index=>window.updateDialog.answer(index);
  const close=()=>answer(data.cancelId);
  document.getElementById('close').onclick=close;
  document.addEventListener('keydown',event=>{if(event.key==='Escape'){event.preventDefault();close();}});
  const actions=document.getElementById('actions');
  // Keep the primary action on the right and the less disruptive action focused.
  const order=data.buttons.map((_,index)=>index).reverse();
  for(const index of order){
    const button=document.createElement('button');button.type='button';button.textContent=data.buttons[index];button.dataset.response=index;
    if(index===0)button.className='primary';button.onclick=()=>answer(index);actions.append(button);
  }
  actions.querySelector('[data-response="'+data.cancelId+'"]').focus();
  return true;
})();
