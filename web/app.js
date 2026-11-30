"use strict";
const $ = (id) => document.getElementById(id);
const tg = window.Telegram?.WebApp;
const state = { me: null, servers: [], catalog: [], orders: [], orderFilter: "all", page: "market", ready: false, navVersion: 0 };
const formatter = new Intl.NumberFormat("ru-RU", { style: "currency", currency: "RUB", maximumFractionDigits: 2 });
const gameFormatter = new Intl.NumberFormat("ru-RU");
const fmt = (v) => formatter.format(Number(v) / 100);
const statuses = { active:"Активно", pending:"На проверке", reserved:"В резерве", transferred:"Ожидает подтверждения", sold:"Продано", archived:"Снято", rejected:"Отклонено", completed:"Завершено", disputed:"Спор", refunded:"Возврат", paid:"Оплачен", expired:"Истёк", failed:"Ошибка", creating:"Создаётся" };
const kinds = {deposit:"Пополнение", purchase:"Покупка (резерв)", sale:"Продажа", refund:"Возврат"};

function el(tag, cls = "", value) {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (value !== undefined) node.textContent = String(value);
  return node;
}
function icon(name, cls = "") {
  const svg = document.createElementNS("http://www.w3.org/2000/svg","svg");
  svg.setAttribute("class","icon "+cls); svg.setAttribute("viewBox","0 0 24 24");
  svg.setAttribute("aria-hidden","true");
  const use = document.createElementNS("http://www.w3.org/2000/svg","use");
  use.setAttribute("href","/assets/icons.svg#"+name); svg.append(use); return svg;
}
function replace(node, ...children) { node.replaceChildren(...children); }
function toast(message, error = false) {
  const n = $("toast"); n.textContent = message; n.classList.toggle("error", error); n.hidden = false;
  clearTimeout(toast.timer); toast.timer = setTimeout(() => n.hidden = true, 4200);
}
function notice(title, text, retry = false) {
  $("notice").hidden = false; $("notice-title").textContent = title; $("notice-text").textContent = text; $("retry").hidden = !retry;
}
function empty(title, message, action) {
  const n = el("div","empty"); n.append(icon("box","empty-icon"), el("strong","",title),el("p","",message));
  if (action) n.append(button(action[0],action[1],"secondary"));
  return n;
}
function button(text, handler, variant = "primary") {
  const n = el("button","button "+variant); n.type = "button";
  const actionIcons = [
    [/^(Купить|Выплатить|Вернуть)/,"wallet"],[/^(Оплатить|Перейти к оплате)/,"crypto"],
    [/^Проверить/,"refresh"],[/^(Подтвердить|Передача выполнена|Одобрить)/,"check"],
    [/^(Открыть спор|Зарезервировать)/,"shield"],[/^(Связаться|Поддержка)/,"support"],
    [/^(Разместить|Выставить)/,"plus"],[/^Открыть витрину/,"market"],
    [/^(Отмена|Отменить|Снять|Отклонить)/,"close"],[/^Подробнее/,"chevron"],[/^(Оставить отзыв|Опубликовать отзыв)/,"star"],[/^(Профиль продавца|Открыть профиль)/,"profile"]
  ];
  const actionIcon = actionIcons.find(([rule])=>rule.test(text));
  if(actionIcon)n.append(icon(actionIcon[1]));
  n.append(el("span","",text));
  n.addEventListener("click", async () => {
    if (n.disabled) return;
    n.disabled = true;
    try { await handler(); } catch(e) { toast(e.message || "Ошибка",true); }
    finally { n.disabled = false; }
  });
  return n;
}
function tag(status) { return el("span","tag "+status,statuses[status] || status); }
function date(value) { return new Date(value).toLocaleString("ru-RU",{dateStyle:"short",timeStyle:"short"}); }
async function api(path, data) {
  if (!tg?.initData) throw new Error("Откройте RakMarket через Telegram-бота.");
  const response = await fetch("/api/"+path,{method:data===undefined?"GET":"POST",headers:{
    "X-Telegram-Init-Data":tg.initData, ...(data===undefined?{}:{"Content-Type":"application/json"})
  },body:data===undefined?undefined:JSON.stringify(data),cache:"no-store"});
  let payload;
  try { payload = await response.json(); } catch { throw new Error("Сервер временно недоступен."); }
  if (!response.ok) throw new Error(payload.error || "Не удалось выполнить операцию.");
  return payload;
}
function updateMe(data) {
  state.me = data; $("top-balance").textContent = fmt(data.balance); $("wallet-balance").textContent = fmt(data.balance);
  $("profile-name").textContent = data.name; hydrateAvatar($("profile-initials"),data.id,data.name); $("profile-user").textContent = data.username ? "@"+data.username : "Telegram ID: "+data.id;
  $("admin-link").hidden = !data.admin; $("testnet").hidden = !data.testnet;
  $("payments-unavailable").hidden = data.payments_enabled !== false;
  $("deposit-form").querySelector('[type=submit]').disabled = data.payments_enabled === false;
  if (data.testnet) {
    notice("Тестовый режим","Crypto Pay работает в тестовой сети. Сделки и пополнения не предназначены для реальных расчётов.");
  }
}
async function refreshMe() { updateMe(await api("me")); }
function openLink(url) {
  const u = new URL(url);
  if (u.protocol !== "https:" || !["t.me","telegram.me"].includes(u.hostname)) throw new Error("Некорректная ссылка.");
  if (tg?.openTelegramLink) tg.openTelegramLink(u.href);
  else window.open(u.href,"_blank","noopener");
}
function openModal(...nodes) { replace($("modal-body"),...nodes); if (!$("modal").open) $("modal").showModal(); $("modal").scrollTop=0; }
function closeModal() { $("modal").close(); }
function ask(title, text, action, label = "Подтвердить") {
  openModal(el("h2","",title),el("p","",text),button(label,async()=>{await action(); closeModal();},"primary wide"),
    button("Отмена",closeModal,"secondary wide"));
}
function initials(name) {
  return (String(name||"").trim().split(/\s+/).slice(0,2).map(x=>Array.from(x)[0]).join("")||"R").toUpperCase();
}
const avatarURLs=new Map();
const avatarRequests=new Map();
async function getAvatar(id) {
  const key=String(id);
  if(avatarURLs.has(key))return avatarURLs.get(key);
  if(avatarRequests.has(key))return avatarRequests.get(key);
  const request=(async()=>{
    try {
      const response=await fetch("/api/avatars/"+encodeURIComponent(key),{
        headers:{"X-Telegram-Init-Data":tg.initData},cache:"no-store"
      });
      if(!response.ok)return null;
      const blob=await response.blob();
      if(!["image/jpeg","image/png","image/webp"].includes(blob.type)||blob.size>524288)return null;
      const url=URL.createObjectURL(blob);
      avatarURLs.set(key,url);
      while(avatarURLs.size>24){
        const first=avatarURLs.keys().next().value;URL.revokeObjectURL(avatarURLs.get(first));avatarURLs.delete(first);
      }
      return url;
    }catch{return null;}
    finally{avatarRequests.delete(key);}
  })();
  avatarRequests.set(key,request);
  return request;
}
async function hydrateAvatar(node,id,name) {
  const key=String(id);
  if(node.dataset.avatarId===key&&node.querySelector("img"))return;
  node.dataset.avatarId=key;node.textContent=initials(name);
  const src=await getAvatar(id);
  if(!src||!node.isConnected||node.dataset.avatarId!==key)return;
  const img=el("img","telegram-avatar");img.alt="";img.decoding="async";
  img.addEventListener("load",()=>{if(node.isConnected&&node.dataset.avatarId===key)replace(node,img);},{once:true});
  img.src=src;
}
function starRow(value) {
  const n=el("div","stars");
  n.setAttribute("aria-label",Number(value)+" из 5");
  for(let i=1;i<=5;i++)n.append(icon("star",i<=Math.round(Number(value))?"star filled":"star"));
  return n;
}
function ratingLabel(rating,count) {
  const n=el("span","rating-label");
  n.append(icon("star","rating-star"),el("span","",Number(count)>0?Number(rating).toFixed(1)+" ("+count+")":"Нет отзывов"));
  return n;
}
function statsContent(profile) {
  const stats=[
    ["rating",Number(profile.review_count)>0?Number(profile.rating).toFixed(1):"—","Рейтинг"],
    ["sales",profile.sales_count,"Продаж"],
    ["purchases",profile.purchases_count,"Покупок"],
    ["active",profile.active_count,"Объявлений"]
  ];
  return stats.map(([cls,value,label])=>{
    const box=el("div","profile-stat "+cls);
    const strong=el("strong","stat-value");
    if(cls==="rating")strong.append(icon("star","rating-star"));
    strong.append(document.createTextNode(String(value??0)));
    box.append(strong,el("span","",label));return box;
  });
}
function reviewCard(review) {
  const card=el("article","review-card");
  const head=el("div","review-head"),info=el("div","review-identity");
  info.append(el("span","review-avatar",initials(review.reviewer_name)),el("strong","",review.reviewer_name||"Покупатель"));
  head.append(info,starRow(review.rating));
  card.append(head,el("p","review-listing",review.listing_title||"Завершённая сделка"));
  if(review.comment)card.append(el("p","review-comment",review.comment));
  const footer=el("div","review-footer");
  const checked=el("span","review-verified");checked.append(icon("check"),el("span","","Покупка подтверждена"));
  footer.append(checked,el("span","muted",date(review.created_at)));card.append(footer);return card;
}
function sellerLink(item) {
  const n=el("button","seller-link");n.type="button";
  n.append(icon("profile"),el("span","seller-link-name",item.seller_name||"Продавец"),ratingLabel(item.seller_rating,item.review_count));
  n.addEventListener("click",async()=>{try{await showPublicProfile(item.seller_id);}catch(e){toast(e.message,true);}});
  return n;
}
async function showPublicProfile(id) {
  const data=await api("profiles/"+id),p=data.profile;
  const hero=el("section","profile-hero public-profile");
  const identity=el("div","profile-identity");
  const text=el("div","profile-user-info");
  text.append(el("h2","",p.name||"Продавец"),el("span","muted","На RakMarket с "+new Date(p.created_at).toLocaleDateString("ru-RU")));
  const avatar=el("div","user-avatar",initials(p.name));identity.append(avatar,text);hydrateAvatar(avatar,p.id,p.name);
  hero.append(identity);
  if(p.bio)hero.append(el("p","profile-bio",p.bio));
  const stats=el("div","profile-stats");stats.append(...statsContent(p));hero.append(stats);
  const reviewHeading=el("div","review-banner compact");
  const reviewText=el("div");reviewText.append(el("h3","","Отзывы · "+p.review_count),el("p","","Только завершённые покупки"));
  reviewHeading.append(reviewText,icon("star","review-banner-icon"));
  const reviews=el("div","stack");reviews.append(...(data.reviews.length?data.reviews.map(reviewCard):[empty("Пока нет отзывов","Отзывы появятся после завершённых покупок.")]));
  const listings=el("div","stack");
  listings.append(...(data.listings.length?data.listings.map(item=>{
    const card=stackCard(item.title,null,item.server+" · "+item.level+" LVL · "+fmt(item.price));
    actions(card,button("Подробнее",()=>showListing({...item,seller_rating:p.rating,review_count:p.review_count}),"secondary"));
    return card;
  }):[empty("Нет активных объявлений","Новые объявления появятся здесь.")]));
  openModal(hero,reviewHeading,reviews,el("h3","section-title","Объявления · "+p.active_count),listings);
}
async function loadProfile() {
  await refreshMe();
  const data=await api("profiles/"+state.me.id),p=data.profile;
  state.profile=p;
  $("profile-since").textContent="На RakMarket с "+new Date(p.created_at).toLocaleDateString("ru-RU");
  $("profile-bio").textContent=p.bio||"";$("profile-bio").hidden=!p.bio;
  replace($("profile-stats"),...statsContent(p));
  $("profile-review-count").textContent=p.review_count;
  replace($("profile-reviews"),...(data.reviews.length?data.reviews.map(reviewCard):[empty("Пока нет отзывов","Покупатели смогут оценить завершённые сделки.")]));
}
function editProfile() {
  const bio=el("textarea","profile-edit-input");bio.rows=5;bio.maxLength=300;bio.placeholder="О себе (до 300 символов)";
  bio.value=state.profile?.bio||"";
  openModal(el("h2","","Редактирование профиля"),el("p","muted","Описание видно другим пользователям. Не добавляйте личные данные и пароли."),bio,
    button("Сохранить",async()=>{await api("profile",{bio:bio.value.trim()});closeModal();await loadProfile();toast("Профиль обновлён");},"primary wide"));
}
function leaveReview(order) {
  let rating=0;
  const heading=el("div","review-banner compact feedback-banner");
  const title=el("div");title.append(el("h2","","Оставить отзыв"),el("p","",order.seller_name||"Продавец"));heading.append(title,icon("star","review-banner-icon"));
  const choices=el("div","rating-choices");choices.setAttribute("aria-label","Оценка сделки");
  const label=el("p","rating-description","Выберите от 1 до 5 звёзд");
  const text=el("textarea","review-input");text.rows=4;text.maxLength=500;text.placeholder="Расскажите о сделке (необязательно)";
  const submit=button("Опубликовать отзыв",async()=>{
    if(!rating)throw new Error("Выберите оценку.");
    await api("orders/"+order.id+"/review",{rating,comment:text.value.trim()});
    closeModal();await loadOrders();toast("Отзыв опубликован");
  },"primary wide");submit.disabled=true;
  const buttons=[];
  for(let i=1;i<=5;i++){
    const choice=el("button","rating-choice");choice.type="button";choice.setAttribute("aria-label",i+" из 5");choice.setAttribute("aria-pressed","false");choice.append(icon("star"));
    choice.addEventListener("click",()=>{rating=i;buttons.forEach((b,j)=>{b.classList.toggle("selected",j<i);b.setAttribute("aria-pressed",String(j+1===i));});label.textContent=i+" из 5";submit.disabled=false;});
    buttons.push(choice);choices.append(choice);
  }
  openModal(heading,label,choices,text,el("p","muted","Отзыв станет публичным. Не указывайте личные данные или пароли."),submit);
}
function art(item) {
  const n=el("div","listing-art"); n.append(el("span","level-badge",item.level+" LVL"),icon("account","listing-icon")); return n;
}
function showListing(item) {
  const own = Number(item.seller_id)===Number(state.me?.id);
  const nodes = [el("h2","",item.title), art(item), el("p","",item.description),
    el("p","", "Сервер: "+item.server+"\nИгровой ник: "+item.nickname+"\nУровень: "+item.level+
      "\nИгровые деньги: "+gameFormatter.format(item.game_money)), sellerLink(item),
    el("div","price",fmt(item.price)), el("div","info","Средства будут зарезервированы до подтверждения передачи. Покупайте только аккаунты, передача которых разрешена.")];
  if (own) nodes.push(button("Это ваше объявление",()=>{closeModal();return navigate("sell");},"secondary wide"));
  else nodes.push(button("Купить за "+fmt(item.price),()=>{
    ask("Подтвердить покупку","Будет зарезервировано "+fmt(item.price)+". Подтвердите только если готовы провести сделку.",async()=>{
      await api("listings/"+item.id+"/buy",{}); await refreshMe(); toast("Сделка создана"); await navigate("orders");
    },"Зарезервировать средства");
  },"primary wide"));
  openModal(...nodes);
}
function serverOption(s) {
  const option=el("option","",s.label);option.value=String(s.id);return option;
}
function renderServerPicker() {
  const select=$("server-select"),selected=select.value;
  const query=$("server-search").value.trim().toUpperCase().replaceAll("Ё","Е");
  const numberQuery=/^\d{1,2}$/.test(query);
  const matches=state.servers.filter(s=>numberQuery?Number(query)===s.id:
    s.label.includes(query)||String(s.alias||"").toUpperCase().replaceAll("Ё","Е").includes(query));
  const current=state.servers.find(s=>String(s.id)===selected);
  if(current&&!matches.some(s=>s.id===current.id))matches.unshift(current);
  const placeholder=el("option","","Выберите сервер");placeholder.value="";
  replace(select,placeholder,...matches.map(serverOption));
  select.value=selected;
  $("server-count").textContent=query?"Найдено: "+matches.length:state.servers.length+" сервера";
}
async function loadServers() {
  state.servers=await api("servers");
  renderServerPicker();
  const filter=$("catalog-server"),selected=filter.value;
  const all=el("option","","Все серверы");all.value="";
  replace(filter,all,...state.servers.map(serverOption));filter.value=selected;
}
function serverId(value) {
  const text=String(value||"").trim().toUpperCase();
  const direct=state.servers.find(s=>s.name===text||s.label.toUpperCase()===text||String(s.alias||"").toUpperCase().replaceAll("Ё","Е")===text.replaceAll("Ё","Е"));
  if(direct)return String(direct.id);
  const match=text.match(/^(?:№\s*)?(\d{1,2})(?:\s*[·|—-]\s*([A-Z]+))?$/);
  if(!match)return "";
  const candidate=state.servers.find(s=>s.id===Number(match[1]));
  return candidate&&(!match[2]||match[2]===candidate.name)?String(candidate.id):"";
}
function renderCatalog() {
  let items = state.catalog.filter(i=>[i.title,i.server,i.nickname,i.description].join(" ").toLowerCase().includes($("search").value.trim().toLowerCase()));
  const selectedServer=$("catalog-server").value;
  if(selectedServer)items=items.filter(i=>serverId(i.server)===selectedServer);
  const sort=$("sort").value;
  if (sort==="cheap") items.sort((a,b)=>a.price-b.price);
  if (sort==="expensive") items.sort((a,b)=>b.price-a.price);
  if (sort==="level") items.sort((a,b)=>b.level-a.level);
  $("catalog-count").textContent = items.length;
  if (!items.length) {
    replace($("catalog"),empty("Пока нет аккаунтов",state.ready?"Разместите своё объявление или измените поиск.":"Откройте приложение из Telegram, чтобы увидеть реальные объявления.",
      state.ready?["Разместить объявление",()=>navigate("sell")]:undefined));
    return;
  }
  replace($("catalog"),...items.map(item=>{
    const card=el("article","listing"), info=el("div","listing-info");
    info.append(el("h3","listing-title",item.title),el("span","listing-meta",item.server+" · "+item.nickname),
        el("span","listing-meta",gameFormatter.format(item.game_money)+" игровых ₽"),
        el("span","listing-price",fmt(item.price)),sellerLink(item),button("Подробнее",()=>showListing(item),"secondary"));
    card.append(art(item),info); return card;
  }));
}
async function loadCatalog() { state.catalog=await api("catalog"); renderCatalog(); }
function stackCard(title,status,details) {
  const n=el("article","stack-card"), row=el("div","row"); row.append(el("h3","",title));
  if(status) row.append(tag(status)); n.append(row);
  if(details) n.append(el("p","",details)); return n;
}
function actions(card,...buttons) { const n=el("div","actions"); n.append(...buttons); card.append(n); }
async function loadOwn() {
  const items=await api("listings/mine");
  replace($("my-listings"),...(items.length?items.map(i=>{
    const card=stackCard(i.title,i.status,i.server+" · "+i.level+" LVL · "+fmt(i.price)+"\n№"+i.id);
    if (["active","pending","rejected"].includes(i.status)) actions(card,button("Снять объявление",()=>ask("Снять объявление?","Оно исчезнет с витрины.",async()=>{
      await api("listings/"+i.id+"/archive",{}); await loadOwn(); toast("Объявление снято");
    }),"secondary"));
    return card;
  }):[empty("Нет объявлений","Заполните форму выше, чтобы начать продавать.")]));
}
async function act(order,action,reason) {
  await api("orders/"+order.id+"/action",{action,...(reason?{reason}:{})});
  await refreshMe(); await loadOrders(); toast("Статус сделки обновлён");
}
function dispute(order) {
  const text=el("textarea"); text.placeholder="Опишите проблему (от 10 символов)"; text.rows=4; text.maxLength=800;
  openModal(el("h2","","Открыть спор"),el("p","","Средства останутся в резерве, пока поддержка не разберётся."),text,
    button("Открыть спор",async()=>{if(text.value.trim().length<10)throw new Error("Опишите проблему подробнее.");await act(order,"dispute",text.value.trim());closeModal();},"primary wide"));
}
function renderOrders() {
  const items=state.orders.filter(o=>state.orderFilter==="all"||Number(o[state.orderFilter+"_id"])===Number(state.me.id));
  replace($("orders-list"),...(items.length?items.map(o=>{
    const seller=Number(o.seller_id)===Number(state.me.id), peer=seller?o.buyer_username:o.seller_username;
    const card=stackCard("№"+o.id+" · "+o.title,o.status,(seller?"Продажа":"Покупка")+" · "+fmt(o.amount)+"\n"+o.server+" · "+o.nickname+"\n"+date(o.created_at));
    const buttons=[];
    if (peer && ["reserved","transferred","disputed"].includes(o.status)) buttons.push(button(seller?"Связаться с покупателем":"Связаться с продавцом",()=>openLink("https://t.me/"+peer),"secondary"));
    if (seller&&o.status==="reserved") {
      buttons.push(button("Передача выполнена",()=>ask("Подтвердить передачу?","Отмечайте только после разрешённой передачи аккаунта.",()=>act(o,"transfer"))));
      buttons.push(button("Отменить и вернуть средства",()=>ask("Отменить сделку?","Средства будут возвращены покупателю.",()=>act(o,"cancel")),"secondary"));
    }
    if (!seller&&o.status==="transferred") buttons.push(button("Подтвердить получение",()=>ask("Завершить сделку?","Проверьте передачу. После подтверждения средства будут зачислены продавцу.",()=>act(o,"confirm"),"Подтвердить получение")));
    if (["reserved","transferred"].includes(o.status)) buttons.push(button("Открыть спор",()=>dispute(o),"danger"));
    if (o.status==="disputed") {
      card.append(el("p","",o.dispute||"Спор открыт."));
      buttons.push(button("Поддержка",()=>openLink("https://t.me/rakcrmp_support"),"secondary"));
    }
    if(o.status==="completed") {
      if(o.review_rating!=null){
        const existing=el("div","order-review");existing.append(el("span","muted",seller?"Отзыв покупателя":"Ваш отзыв"),starRow(o.review_rating));
        if(o.review_comment)existing.append(el("p","",o.review_comment));card.append(existing);
      } else if(!seller) buttons.push(button("Оставить отзыв",()=>leaveReview(o)));
      if(!seller)buttons.push(button("Профиль продавца",()=>showPublicProfile(o.seller_id),"secondary"));
    }
    if(buttons.length)actions(card,...buttons);
    return card;
  }):[empty("Нет сделок","Здесь появятся ваши покупки и продажи.",["Открыть витрину",()=>navigate("market")])]));
}
async function loadOrders() { state.orders=await api("orders"); renderOrders(); }
async function checkDeposit(d) {
  const result=await api("deposits/"+d.id+"/check",{});
  toast(result.status==="paid"?"Оплата подтверждена":result.status==="active"?"Оплата пока не найдена":statuses[result.status]||result.status);
  await loadWallet();
}
async function loadWallet() {
  const data=await api("wallet"); $("wallet-balance").textContent=fmt(data.balance); $("top-balance").textContent=fmt(data.balance);
  if(state.me)state.me.balance=data.balance;
  replace($("deposits"),...(data.deposits.length?data.deposits.map(d=>{
    const card=stackCard(fmt(d.amount),d.status,date(d.created_at));
    if(d.status==="active"&&d.invoice_url)actions(card,button("Оплатить",()=>openLink(d.invoice_url)),button("Проверить",()=>checkDeposit(d),"secondary"));
    return card;
  }):[empty("Нет счетов","Создайте счёт для пополнения.")]));
  replace($("events"),...(data.events.length?data.events.map(ev=>{
    const card=el("div","stack-card"),row=el("div","row"); const left=el("div");
    left.append(el("h3","",kinds[ev.kind]||ev.kind),el("p","",date(ev.created_at)));
    row.append(left,el("strong",ev.delta>0?"amount-positive":"amount-negative",(ev.delta>0?"+":"")+fmt(ev.delta)));card.append(row);return card;
  }):[empty("Нет операций","Здесь будет история движения средств.")]));
}
async function loadAdmin() {
  const data=await api("admin/queue");
  replace($("admin-listings"),...(data.listings.length?data.listings.map(i=>{
    const card=stackCard(i.title,i.status,i.description+"\n"+i.server+" · "+i.nickname+" · "+i.level+" LVL · "+fmt(i.price)+"\nПродавец: "+i.seller_name);
    const moderate=async approve=>{await api("admin/listings/"+i.id,{approve});await loadAdmin();toast("Объявление обработано");};
    actions(card,button("Одобрить",()=>moderate(true)),button("Отклонить",()=>moderate(false),"danger"));return card;
  }):[empty("Нет объявлений на проверке","Все объявления обработаны.")]));
  replace($("admin-orders"),...(data.disputes.length?data.disputes.map(o=>{
    const card=stackCard("№"+o.id+" · "+o.title,o.status,fmt(o.amount)+"\nПокупатель: "+o.buyer_id+" · Продавец: "+o.seller_id+"\n"+o.dispute);
    const resolve=action=>ask("Разрешить спор?","Решение окончательно меняет баланс участников.",async()=>{await api("admin/orders/"+o.id,{action});await loadAdmin();toast("Спор разрешён");});
    actions(card,button("Выплатить продавцу",()=>resolve("resolve_release")),button("Вернуть покупателю",()=>resolve("resolve_refund"),"secondary"));return card;
  }):[empty("Нет споров","Активные споры появятся здесь.")]));
}
const loaders={market:loadCatalog,sell:loadOwn,orders:loadOrders,wallet:loadWallet,admin:loadAdmin,profile:loadProfile};
async function navigate(page) {
  if(!state.ready && page!=="market") { toast("Откройте RakMarket в Telegram.",true);return; }
  if(page==="admin"&&!state.me?.admin)return;
  const version=++state.navVersion; state.page=page;
  document.querySelectorAll(".page").forEach(n=>n.hidden=n.id!==page);
  document.querySelectorAll(".navigation .nav-item").forEach(n=>n.classList.toggle("active",n.dataset.nav===page));
  window.scrollTo(0,0);
  if(state.ready)try{await loaders[page]?.();}catch(e){if(version===state.navVersion)toast(e.message,true);}
}
async function init() {
  try{tg?.ready();tg?.expand();tg?.setHeaderColor("#0b0b10");tg?.setBackgroundColor("#0b0b10");}catch{}
  if(!tg?.initData){notice("Откройте RakMarket в Telegram","В браузере доступен только внешний вид. Для покупок и продаж запустите Mini App из бота.");renderCatalog();return;}
  try {
    $("notice").hidden=true;
    await refreshMe();await loadServers();state.ready=true;
    const requested=new URLSearchParams(location.search).get("page");
    await navigate(["market","sell","orders","wallet","profile"].includes(requested)?requested:"market");
  }catch(e){notice("Не удалось подключиться",e.message,true);renderCatalog();}
}
document.querySelectorAll("[data-nav]").forEach(n=>n.addEventListener("click",()=>navigate(n.dataset.nav)));
$("edit-profile").addEventListener("click",editProfile);
$("search").addEventListener("input",renderCatalog);$("sort").addEventListener("change",renderCatalog);
$("catalog-server").addEventListener("change",renderCatalog);
$("server-search").addEventListener("input",renderServerPicker);
$("reload").addEventListener("click",()=>state.ready?loadCatalog().catch(e=>toast(e.message,true)):init());
$("retry").addEventListener("click",init);
$("close-modal").addEventListener("click",closeModal);
$("modal").addEventListener("click",e=>{if(e.target===$("modal"))closeModal();});
document.querySelectorAll("[data-order-filter]").forEach(n=>n.addEventListener("click",()=>{
  state.orderFilter=n.dataset.orderFilter;document.querySelectorAll("[data-order-filter]").forEach(x=>x.classList.toggle("active",x===n));if(state.me)renderOrders();
}));
document.querySelectorAll("[data-amount]").forEach(n=>n.addEventListener("click",()=>$("deposit-form").elements.amount.value=n.dataset.amount));
$("sell-form").addEventListener("submit",async e=>{
  e.preventDefault();const form=e.currentTarget,submit=form.querySelector("[type=submit]");if(submit.disabled)return;submit.disabled=true;
  try{
    const data=Object.fromEntries(new FormData(form));data.ownership=form.elements.ownership.checked;
    const item=await api("listings",data); form.reset(); renderServerPicker(); await loadOwn();toast(item.status==="pending"?"Отправлено на модерацию":"Объявление опубликовано");
  }catch(e){toast(e.message,true);}finally{submit.disabled=false;}
});
$("deposit-form").addEventListener("submit",async e=>{
  e.preventDefault();const form=e.currentTarget,submit=form.querySelector("[type=submit]");if(submit.disabled)return;submit.disabled=true;
  try{
    const d=await api("deposits",{amount:form.elements.amount.value});form.reset();await loadWallet();openModal(el("h2","","Счёт создан"),el("p","","Сумма: "+fmt(d.amount)+"\nОплатите счёт в Crypto Bot, затем нажмите «Проверить»."),
      button("Перейти к оплате",()=>openLink(d.invoice_url),"primary wide"),button("Проверить оплату",async()=>{await checkDeposit(d);closeModal();},"secondary wide"));
  }catch(e){toast(e.message,true);}finally{submit.disabled=false;}
});
setInterval(()=>{if(state.ready&&state.page==="wallet"&&!document.hidden)loadWallet().catch(()=>{});},30000);
init();
