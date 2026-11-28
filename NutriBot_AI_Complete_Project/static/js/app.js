const NUTRIBOT_NUTRIENTS = {calories:'Calories', protein_g:'Protein', carbs_g:'Carbohydrates', fat_g:'Fat', fibre_g:'Fibre'};
async function nbApi(url, options={}){ options.headers={...(options.headers||{}),'Content-Type':'application/json'}; const response=await fetch(url,options); let data={}; try{data=await response.json();}catch(_e){} if(!response.ok && !data.error) data.error='Something went wrong.'; return data; }
function escapeHtml(value){return String(value??'').replace(/[&<>'"]/g, c=>({'&':'&amp;','<':'&lt;','>':'&gt;',"'":'&#39;','"':'&quot;'}[c]));}
function fmt(value, suffix=''){return value===null||value===undefined||value===''?'Not available':(Number(value).toLocaleString(undefined,{maximumFractionDigits:2})+suffix);}
function categoryLabel(value){return String(value||'').replaceAll('_',' ').replace(/\b\w/g,c=>c.toUpperCase());}
function provenanceLabel(value){return ({starter_reference:'Starter reference',recipe_estimate:'Recipe estimate',missing:'Not available',user_added:'User added'}[value]||categoryLabel(value));}
function statusClass(value){return value==='recipe_estimate'?'status-recipe':value==='missing'?'status-missing':value==='user_added'?'status-user':'status-reference';}
function categoryClass(value){return 'category-'+String(value||'').split('_')[0].toLowerCase();}
function foodGlyph(value){const c=String(value||'');if(c.includes('fruit'))return '◉';if(c.includes('vegetable'))return '✦';if(c.includes('dairy'))return '◒';if(c.includes('nuts')||c.includes('seeds'))return '●';if(c.includes('dessert'))return '◆';if(c.includes('non_vegetarian'))return '◍';return '◌';}
function foodSuggestion(food){return '<button class="suggestion" data-food-id="'+food.id+'"><span class="food-avatar '+categoryClass(food.category)+'">'+foodGlyph(food.category)+'</span><span><strong>'+escapeHtml(food.name)+'</strong><small>'+escapeHtml(categoryLabel(food.category))+' · '+fmt(food.calories_100g,' kcal / 100 g')+'</small></span></button>';}
function metricCard(label,value,unit){return '<div class="metric-card"><span>'+label+'</span><strong>'+fmt(value,' '+unit)+'</strong><small>per 100 g</small></div>';}
function nbToast(message){const toast=document.querySelector('#toast');if(!toast)return;toast.textContent=message;toast.classList.add('show');clearTimeout(window._nbToast);window._nbToast=setTimeout(()=>toast.classList.remove('show'),2600);}
document.addEventListener('DOMContentLoaded',()=>{const menu=document.querySelector('#menuButton'),sidebar=document.querySelector('#sidebar');if(menu)menu.onclick=()=>sidebar.classList.toggle('open');});

