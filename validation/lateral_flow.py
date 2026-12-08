"""Integrate native accepted-endpoint lateral rates using backward Euler."""
import math

def integrate_lateral(run):
    data=run['lateral_flows'];links=data['links'];series=data['series']
    if data['unit']!='m3/day' or not links or len({v['name'] for v in links})!=len(links):
        raise ValueError('Unique native links and m3/day rates required.')
    if set(series)!={v['name'] for v in links}:raise ValueError('Missing or unexpected lateral rates.')
    times=[v['time_h'] for v in series[links[0]['name']]]
    if len(times)<2 or abs(times[0])>1e-10 or any(not math.isfinite(t) for t in times) or any(b<=a for a,b in zip(times,times[1:])):
        raise ValueError('Rates need increasing accepted times from zero.')
    n=len(run['column_cells']);by_link={};columns=[[0.]*len(times) for _ in range(n)]
    for link in links:
        values=series[link['name']];s,e=link['source_column'],link['target_column']
        if not 0<=s<e<n or e!=s+1:raise ValueError('Expected adjacent left-to-right grid links.')
        if [v['time_h'] for v in values]!=times or any(not math.isfinite(v['flow_m3_day']) for v in values):raise ValueError('Rates must be finite and share accepted times.')
        cumulative=[0.];positive=negative=0.
        for k in range(1,len(times)):
            volume=values[k]['flow_m3_day']*(times[k]-times[k-1])/24
            cumulative.append(cumulative[-1]+volume)
            positive+=max(0.,volume);negative+=min(0.,volume)
        by_link[link['name']]=dict(cumulative_m3=cumulative,positive_m3=positive,negative_m3=negative)
        for k,v in enumerate(cumulative):columns[s][k]-=v;columns[e][k]+=v
    return dict(times_h=times,column_net_m3=columns,links=by_link,
                method='Right endpoint over each accepted interval; hours/24 converts to days.')
