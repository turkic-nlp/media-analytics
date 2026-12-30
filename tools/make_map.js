// Rebuilds site/map.js. Only needed to change the map, for example to place a new region (see pts: longitude, latitude).
//   mkdir /tmp/map && cd /tmp/map && npm i world-atlas topojson-client topojson-simplify d3-geo
//   cp <this file> . && node make_map.js && cp map.js <media-analytics>/site/
const topo=require('topojson-client'),simp=require('topojson-simplify'),fs=require('fs');
(async()=>{const d3=await import('d3-geo');
let w=JSON.parse(fs.readFileSync('node_modules/world-atlas/countries-50m.json'));
w=simp.presimplify(w);w=simp.filter(w,simp.filterWeight(w,0.02));
const fc=topo.feature(w,w.objects.countries);
fc.features=fc.features.filter(f=>f.id!=='010'&&f.geometry);
const proj=d3.geoNaturalEarth1().rotate([-11,0]).precision(1.2);  // cut at the Bering Strait
proj.fitExtent([[2,2],[998,600]],{type:'Sphere'});
const path0=d3.geoPath(proj),path=f=>{const s=path0(f);if(!s)return s;return s.split("Z").filter(Boolean).map(r=>{const p=r.slice(1).split("L").map(q=>q.split(",").map(Number));const o=[];for(const [x,y] of p){const a=x.toFixed(1),b=y.toFixed(1),l=o[o.length-1];if(!l||Math.hypot(l[0]-x,l[1]-y)>=0.8)o.push([+a,+b])}return o.length<3?"":"M"+o.map(q=>q.join(",")).join("L")+"Z"}).join("")};path.centroid=f=>path0.centroid(f);
// Crimea: drawn with Ukraine (UN GA 68/262)
const ru=fc.features.find(f=>f.properties.name==='Russia'),ua=fc.features.find(f=>f.properties.name==='Ukraine');
const polys=g=>g.type==='Polygon'?[g.coordinates]:g.coordinates;
const isCr=p=>{const c=d3.geoCentroid({type:'Polygon',coordinates:p});return c[0]>32&&c[0]<36.7&&c[1]>44&&c[1]<46.3};
const cr=polys(ru.geometry).filter(isCr);if(cr.length){ru.geometry={type:'MultiPolygon',coordinates:polys(ru.geometry).filter(p=>!isCr(p))};ua.geometry={type:'MultiPolygon',coordinates:[...polys(ua.geometry),...cr]};}
const big=f=>{let b=null,m=-1;for(const p of polys(f.geometry)){const g={type:'Polygon',coordinates:p},a=path0.area(g);if(a>m){m=a;b=g}}return path0.centroid(b).map(x=>Math.round(x))};
const out=fc.features.map(f=>[f.id||(f.properties.name==='Kosovo'?'Kosovo':''),f.properties.name,path(f),...big(f)]).filter(x=>x[2]);
const pts={turkey:[33,39],azerbaijan:[48.6,40.4],kazakhstan:[67,48],uzbekistan:[64.5,41.5],kyrgyzstan:[74.7,41.4],turkmenistan:[59,39],southern_azerbaijan:[46.6,37.6],uyghur:[85,41],karakalpakstan:[58.5,43.6],tatarstan:[51,55.4],bashkortostan:[56.5,54.2],chuvashia:[47,55.6],crimea:[34.2,45.3],gagauzia:[28.7,46.1],sakha:[125,64],tuva:[95,51.7],khakassia:[90,53.8],altai:[86.5,50.8],nogai:[45.8,44.7],kumyk:[47.3,43],karachay_balkar:[42.3,43.5]};
const P={};for(const k in pts)P[k]=proj(pts[k]).map(x=>+x.toFixed(1));
fs.writeFileSync('map.js','/* Country shapes: Natural Earth (public domain) via world-atlas (ISC), simplified. Crimea is drawn with Ukraine. */\nconst MAP='+JSON.stringify({countries:out,regions:P})+';\n');
console.log(out.length+' countries written to map.js')})()
