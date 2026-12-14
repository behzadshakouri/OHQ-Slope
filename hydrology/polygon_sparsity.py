"""Explicit structural support for the hash-locked polygon rainfall renderer.

This is not dependency inference for general OHQ expressions. The audited
expressions read local properties, endpoint properties, and one incident-link
average of endpoint heads. A flux residual therefore reaches at most two graph
hops, including reviewed rain/excess and availability-factor endpoints.
"""
import hashlib
import math
from pathlib import Path

# Frozen actual loaded template bytes, reviewed with this implementation.
TEMPLATE_HASHES = {'main_components.json': '3ba42fe17e8aaed5d8f31cc8e0a9aa822e371724c6b82118188c389bca22834e', 'polygon_sealed_components.json': 'a9cb446eda605a9026218c9d36f69ceec00d93e1bc36a24a205a94dbffcd79bb', 'reviewed_surface.json': 'eac975dbee017b039ea10e9fb186013d79547db2338ab7da55defabe3e6ab06d', 'polygon_surface.json': 'e0c200c05a831347f03206b8072f678ac45d2751af6d5a1a6f9d1d1305a4b605'}


def two_hop_support(names, edges):
    if len(set(names))!=len(names):raise ValueError('Duplicate block names')
    index={name:k for k,name in enumerate(names)}
    neighbours=[{k} for k in range(len(names))]
    for a,b in edges:
        if a not in index or b not in index:raise ValueError('Unknown link endpoint')
        i,j=index[a],index[b];neighbours[i].add(j);neighbours[j].add(i)
    return [sorted(set().union(*(neighbours[j] for j in neighbours[k]))) for k in range(len(names))]


def color_columns(rows):
    groups=[];occupied=[]
    for col,support in enumerate(rows):
        support=set(support)
        for group,used in zip(groups,occupied):
            if not support&used:group.append(col);used.update(support);break
        else:groups.append([col]);occupied.append(set(support))
    return groups


def write_polygon_pattern(model, target):
    names=[];edges=[];templates=[]
    for line in Path(model).read_text().splitlines():
        if line.startswith(('loadtemplate;','addtemplate;')):
            templates.append(Path(line.split('filename=',1)[1]));continue
        if not line.strip():continue
        if line.startswith('setvalue;'):
            if not line.startswith('setvalue;object=system,'):raise ValueError('Unaudited quantity override')
            continue
        if line.startswith('create observation;'):continue
        if line.startswith('create source;'):
            fields=dict(x.split('=',1) for x in line.split(';',1)[1].split(','))
            if set(fields)!={'type','name','timeseries'} or fields['type']!='Precipitation' or fields['name']!='Rain':raise ValueError('Unaudited source')
            continue
        if not line.startswith(('create block;','create link;')):raise ValueError('Unaudited model command')
        command,fields=line.split(';',1);fields=dict(x.split('=',1) for x in fields.split(','))
        # Only scalar assignments and the named time-only rainfall source are
        # supported. Expression overrides can introduce distant state reads.
        for key,value in fields.items():
            if key in {'type','name','from','to'}:continue
            if key=='Precipitation' and value=='Rain':continue
            try:valid=math.isfinite(float(value))
            except ValueError:valid=False
            if not valid:raise ValueError('Unaudited nonnumeric object assignment')
        if command=='create block':
            if fields['type'] not in {'Polygon Diagnostic Soil','Catchment','Column Reviewed Excess Collector'}:raise ValueError('Unaudited block type')
            names.append(fields['name'])
        else:
            if fields['type'] not in {'Polygon Diagnostic Link','Column Reviewed Rain Link','Polygon Reviewed Excess Link'}:raise ValueError('Unaudited link type')
            edges.append((fields['from'],fields['to']))
    if len(templates)!=4 or {p.name for p in templates}!=set(TEMPLATE_HASHES):raise ValueError('Unaudited template set')
    for p in templates:
        if hashlib.sha256(p.read_bytes()).hexdigest()!=TEMPLATE_HASHES[p.name]:raise ValueError('Template changed; structural support needs review: '+p.name)
    rows=two_hop_support(names,edges)
    target=Path(target)
    target.write_text(str(len(rows))+'\n'+''.join(str(len(row))+' '+' '.join(map(str,row))+'\n' for row in rows))
    return dict(block_names=names,rows=rows,groups=color_columns(rows),scope='Conservative two-hop support for frozen polygon rainfall templates only')
