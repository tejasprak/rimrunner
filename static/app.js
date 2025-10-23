// RimRunner - Fantasy Basketball Dashboard
// Theme and UI State
let isDark = true;
let showStats = false;
let sortColumn = 'total_value';
let sortDirection = 'desc';
let teamSortColumn = 'win_pct';
let teamSortDirection = 'desc';

// Theme Toggle
function toggleTheme() {
    isDark = !isDark;
    const body = document.getElementById('app-body');
    const icon = document.getElementById('theme-icon');
    const text = document.getElementById('theme-text');

    if (isDark) {
        body.className = 'bg-gray-900 text-gray-100 transition-colors duration-200';
        icon.textContent = '🌙';
        text.textContent = 'Dark';
    } else {
        body.className = 'bg-gray-100 text-gray-900 transition-colors duration-200';
        icon.textContent = '☀️';
        text.textContent = 'Light';
    }
    
    if (window.currentLeagueId) {
        selectLeague(window.currentLeagueId);
    }
}

// Z-Score Color Gradient
function getZScoreColor(z, isDark) {
    const clamped = Math.max(-2, Math.min(2, z));
    const normalized = (clamped + 2) / 4;

    let r, g, b;
    if (normalized > 0.5) {
        const t = (normalized - 0.5) * 2;
        r = Math.round(128 * (1 - t) + 34 * t);
        g = Math.round(128 * (1 - t) + 197 * t);
        b = Math.round(128 * (1 - t) + 94 * t);
    } else {
        const t = normalized * 2;
        r = Math.round(220 * (1 - t) + 128 * t);
        g = Math.round(38 * (1 - t) + 128 * t);
        b = Math.round(38 * (1 - t) + 128 * t);
    }

    return `rgb(${r}, ${g}, ${b})`;
}

// UI Controls
function closeLeague() {
    document.getElementById('league-detail').classList.add('hidden');
}

function refreshCLI() {
    console.clear();
    console.log('✅ CLI Refreshed at', new Date().toLocaleTimeString());
    alert('CLI refreshed! Check browser console (F12) and Flask terminal.');
}

function toggleRosterView() {
    showStats = !showStats;
    document.getElementById('roster-toggle-text').textContent = showStats ? 'Show Z-Scores' : 'Show Stats';
    if (window.currentTeamData) {
        renderMyTeamRoster(window.currentTeamData);
    }
}

function toggleLeagueList() {
    const list = document.getElementById('league-list');
    const icon = document.getElementById('league-toggle-icon');
    const text = document.getElementById('league-toggle-text');

    if (list.classList.contains('hidden')) {
        list.classList.remove('hidden');
        icon.textContent = '▼';
        text.textContent = 'Hide Leagues';
    } else {
        list.classList.add('hidden');
        icon.textContent = '▶';
        text.textContent = 'Show Leagues';
    }
}

// League Selection and Data Loading
function selectLeague(leagueId) {
    window.currentLeagueId = leagueId;
    document.getElementById('league-detail').classList.remove('hidden');

    fetch(`/api/league/${leagueId}`)
        .then(res => res.json())
        .then(data => {
            if (data.error) {
                alert('Error: ' + data.error);
                return;
            }

            renderStandings(data.standings);
            renderMatchup(data.current_matchup);
            renderTransactions(data.transactions, data.my_team_analysis?.team_name);
            
            if (data.my_team_analysis) {
                window.currentTeamData = data.my_team_analysis;
                renderMyTeamRoster(data.my_team_analysis);
            }

            window.teamZScores = data.team_z_scores;
            renderTeamProjections();
        });
}

// Render Functions
function renderStandings(standings) {
    const html = standings.map(team => `
        <div class="flex justify-between items-center p-2 ${team.manager.toLowerCase().includes('tejas') ? 'bg-orange-900/30 border-l-4 border-orange-500' : 'bg-gray-700/50'}">
            <div>
                <span class="font-bold text-gray-300">${team.rank}.</span>
                <span class="ml-2">${team.team_name}</span>
                <span class="text-sm text-gray-400 ml-2">(${team.manager})</span>
            </div>
            <div class="text-sm">
                <span class="text-green-400">${team.wins}W</span>
                <span class="text-red-400 ml-2">${team.losses}L</span>
                ${team.ties > 0 ? `<span class="text-gray-400 ml-2">${team.ties}T</span>` : ''}
            </div>
        </div>
    `).join('');
    document.getElementById('standings-content').innerHTML = html;
}

function renderMatchup(matchup) {
    if (matchup.error) {
        document.getElementById('matchup-content').innerHTML = `<p class="text-gray-400">${matchup.error}</p>`;
        return;
    }

    const categoriesHtml = matchup.categories ? matchup.categories.map(cat => {
        const myWinning = cat.my_score > cat.opp_score;
        const tied = cat.my_score === cat.opp_score;
        
        const myStatDisplay = cat.my_actual !== null
            ? `${cat.my_actual} <span class="text-xs ${isDark ? 'text-gray-500' : 'text-gray-600'}">(${cat.my_projected})</span>`
            : cat.my_projected;
        const oppStatDisplay = cat.opp_actual !== null
            ? `${cat.opp_actual} <span class="text-xs ${isDark ? 'text-gray-500' : 'text-gray-600'}">(${cat.opp_projected})</span>`
            : cat.opp_projected;

        return `
            <div class="flex justify-between items-center py-2 border-b ${isDark ? 'border-gray-700' : 'border-gray-300'}">
                <div class="text-right flex-1">
                    <div class="text-sm font-mono ${myWinning ? 'text-green-400' : tied ? 'text-gray-400' : 'text-red-400'}">
                        ${cat.my_score.toFixed(2)}
                    </div>
                    <div class="text-xs ${isDark ? 'text-gray-400' : 'text-gray-600'}">${myStatDisplay}</div>
                </div>
                <div class="text-center px-4">
                    <div class="font-bold text-xs">${cat.category}</div>
                </div>
                <div class="text-left flex-1">
                    <div class="text-sm font-mono ${!myWinning && !tied ? 'text-green-400' : tied ? 'text-gray-400' : 'text-red-400'}">
                        ${cat.opp_score.toFixed(2)}
                    </div>
                    <div class="text-xs ${isDark ? 'text-gray-400' : 'text-gray-600'}">${oppStatDisplay}</div>
                </div>
            </div>
        `;
    }).join('') : '';

    const totalScore = matchup.total_score || { my_score: 0, opp_score: 0 };

    document.getElementById('matchup-content').innerHTML = `
        <div class="space-y-3">
            <div class="text-center text-gray-400 text-sm">
                Week ${matchup.week}
                ${matchup.has_live_stats ? '<span class="ml-2 text-green-400">● LIVE</span>' : '<span class="ml-2 text-orange-400">📊 Projected</span>'}
            </div>
            <div class="flex justify-between items-center mb-4">
                <div class="text-center flex-1">
                    <div class="font-bold text-orange-400">${matchup.my_team.name}</div>
                    <div class="text-sm text-gray-400">${matchup.my_team.manager}</div>
                </div>
                <div class="text-xl font-bold text-gray-500">VS</div>
                <div class="text-center flex-1">
                    <div class="font-bold">${matchup.opponent.name}</div>
                    <div class="text-sm text-gray-400">${matchup.opponent.manager}</div>
                </div>
            </div>
            ${categoriesHtml}
            <div class="flex justify-between items-center pt-3 border-t-2 ${isDark ? 'border-orange-500' : 'border-orange-400'}">
                <div class="text-lg font-bold ${totalScore.my_score > totalScore.opp_score ? 'text-green-400' : 'text-red-400'}">
                    ${totalScore.my_score}
                </div>
                <div class="text-sm font-bold ${isDark ? 'text-gray-400' : 'text-gray-600'}">TOTAL</div>
                <div class="text-lg font-bold ${totalScore.opp_score > totalScore.my_score ? 'text-green-400' : 'text-red-400'}">
                    ${totalScore.opp_score}
                </div>
            </div>
        </div>
    `;
}

function renderTransactions(transactions, myTeamName) {
    window.allTransactions = transactions;
    window.myTeamName = myTeamName;

    function render(filterMyTeam = false) {
        const filtered = filterMyTeam ? transactions.filter(t => t.is_my_team) : transactions;

        if (filtered.length === 0) {
            document.getElementById('transactions-content').innerHTML = '<p class="text-gray-400 text-sm">📭 No transactions found</p>';
            return;
        }

        const html = filtered.map(txn => `
            <div class="p-3 ${isDark ? 'bg-gray-700/50' : 'bg-gray-200'} rounded text-sm">
                <div class="flex justify-between items-start mb-1">
                    <span class="font-semibold ${isDark ? 'text-orange-400' : 'text-orange-600'}">${txn.type}</span>
                    <span class="${isDark ? 'text-gray-400' : 'text-gray-600'} text-xs">${txn.timestamp}</span>
                </div>
                ${txn.team ? `<div class="text-xs ${isDark ? 'text-gray-500' : 'text-gray-600'} mb-1">${txn.team}</div>` : ''}
                ${txn.players.map(p => `
                    <div class="ml-2 flex items-center">
                        <span class="${p.transaction_type.toLowerCase().includes('add') ? 'text-green-400' : p.transaction_type.toLowerCase().includes('drop') ? 'text-red-400' : 'text-gray-400'}">
                            ${p.transaction_type.toLowerCase().includes('add') ? '+ ' : p.transaction_type.toLowerCase().includes('drop') ? '- ' : '↔ '}
                        </span>
                        <span>${p.name}</span>
                        ${p.transaction_type ? `<span class="ml-2 text-xs ${isDark ? 'text-gray-500' : 'text-gray-600'}">(${p.transaction_type})</span>` : ''}
                    </div>
                `).join('')}
            </div>
        `).join('');
        document.getElementById('transactions-content').innerHTML = html;
    }

    render(false);
    document.getElementById('filter-my-team').addEventListener('change', (e) => render(e.target.checked));
}

// Sorting Functions
function sortTeamProjections(column) {
    if (teamSortColumn === column) {
        teamSortDirection = teamSortDirection === 'asc' ? 'desc' : 'asc';
    } else {
        teamSortColumn = column;
        teamSortDirection = 'desc';
    }
    renderTeamProjections();
}

function sortRoster(column) {
    if (sortColumn === column) {
        sortDirection = sortDirection === 'asc' ? 'desc' : 'asc';
    } else {
        sortColumn = column;
        sortDirection = 'desc';
    }
    renderMyTeamRoster(window.currentTeamData);
}

// Team Projections Rendering
function renderTeamProjections() {
    if (!window.teamZScores || window.teamZScores.length === 0) {
        document.getElementById('z-score-content').innerHTML = '<p class="text-gray-400">Error loading team rankings</p>';
        return;
    }

    const sortedTeams = [...window.teamZScores].sort((a, b) => {
        let aVal, bVal;
        if (teamSortColumn === 'team_name') {
            aVal = a.team_name;
            bVal = b.team_name;
        } else if (teamSortColumn === 'win_pct') {
            aVal = a.win_pct;
            bVal = b.win_pct;
        } else {
            aVal = a.z_scores[teamSortColumn] || 0;
            bVal = b.z_scores[teamSortColumn] || 0;
        }

        if (typeof aVal === 'string') {
            return teamSortDirection === 'asc' ? aVal.localeCompare(bVal) : bVal.localeCompare(aVal);
        }
        return teamSortDirection === 'asc' ? aVal - bVal : bVal - aVal;
    });

    const getSortIcon = (col) => teamSortColumn === col ? (teamSortDirection === 'asc' ? ' ▲' : ' ▼') : '';

    const html = `
        <table class="w-full text-sm">
            <thead class="${isDark ? 'bg-gray-700' : 'bg-gray-200'}">
                <tr class="border-b ${isDark ? 'border-gray-700' : 'border-gray-300'}">
                    <th class="text-left p-2">#</th>
                    <th class="text-left p-2 cursor-pointer hover:bg-gray-600" onclick="sortTeamProjections('team_name')">Team${getSortIcon('team_name')}</th>
                    <th class="text-center p-2">W-L-T</th>
                    <th class="text-center p-2 cursor-pointer hover:bg-gray-600" onclick="sortTeamProjections('win_pct')">Win%${getSortIcon('win_pct')}</th>
                    ${['PTS', 'REB', 'AST', 'STL', 'BLK', '3PM', 'FG%', 'FT%', 'TO'].map(cat => 
                        `<th class="text-center p-2 cursor-pointer hover:bg-gray-600" onclick="sortTeamProjections('${cat}')">${cat}${getSortIcon(cat)}</th>`
                    ).join('')}
                </tr>
            </thead>
            <tbody>
                ${sortedTeams.map((team, idx) => `
                    <tr class="${team.manager.toLowerCase().includes('tejas') ? (isDark ? 'bg-orange-900/30' : 'bg-orange-100') : ''} ${isDark ? 'border-b border-gray-700/50' : 'border-b border-gray-200'}">
                        <td class="p-2 font-bold">${idx + 1}</td>
                        <td class="p-2">
                            <div class="font-bold">${team.team_name}</div>
                            <div class="text-xs ${isDark ? 'text-gray-400' : 'text-gray-600'}">${team.manager}</div>
                        </td>
                        <td class="text-center p-2 text-xs">${team.wins}-${team.losses}-${team.ties}</td>
                        <td class="text-center p-2 font-bold">${team.win_pct.toFixed(3)}</td>
                        ${['PTS', 'REB', 'AST', 'STL', 'BLK', '3PM', 'FG%', 'FT%', 'TO'].map(cat => {
                            const z = team.z_scores[cat] || 0;
                            return `
                                <td class="text-center p-2 z-score-cell">
                                    <div class="z-score-gradient" style="background-color: ${getZScoreColor(z, isDark)};"></div>
                                    <div class="z-score-text ${isDark ? 'text-white' : 'text-gray-900'} font-semibold">${z.toFixed(2)}</div>
                                </td>
                            `;
                        }).join('')}
                    </tr>
                `).join('')}
            </tbody>
        </table>
    `;
    document.getElementById('z-score-content').innerHTML = html;
}

// Roster Rendering
function renderMyTeamRoster(data) {
    if (!data || data.error || !data.players) {
        document.getElementById('my-team-content').innerHTML = '<p class="text-gray-400">No team roster data available</p>';
        return;
    }

    const sortedPlayers = [...data.players].sort((a, b) => {
        let aVal, bVal;
        if (sortColumn === 'name') {
            aVal = a.name;
            bVal = b.name;
        } else if (sortColumn === 'total_value') {
            aVal = a.total_value;
            bVal = b.total_value;
        } else if (sortColumn.includes('_z')) {
            const cat = sortColumn.replace('_z', '').toUpperCase();
            aVal = a.z_scores?.[cat] || 0;
            bVal = b.z_scores?.[cat] || 0;
        } else {
            aVal = a[sortColumn] || 0;
            bVal = b[sortColumn] || 0;
        }

        if (typeof aVal === 'string') {
            return sortDirection === 'asc' ? aVal.localeCompare(bVal) : bVal.localeCompare(aVal);
        }
        return sortDirection === 'asc' ? aVal - bVal : bVal - aVal;
    });

    const getSortIcon = (col) => sortColumn === col ? (sortDirection === 'asc' ? ' ▲' : ' ▼') : '';

    const html = `
        <table class="w-full text-sm">
            <thead class="${isDark ? 'bg-gray-700' : 'bg-gray-200'}">
                <tr class="border-b ${isDark ? 'border-gray-700' : 'border-gray-300'}">
                    <th class="text-left p-2">#</th>
                    <th class="text-left p-2 cursor-pointer hover:bg-gray-600" onclick="sortRoster('name')">Player${getSortIcon('name')}</th>
                    <th class="text-center p-2">Pos</th>
                    <th class="text-center p-2 cursor-pointer hover:bg-gray-600" onclick="sortRoster('games')">G${getSortIcon('games')}</th>
                    <th class="text-center p-2 cursor-pointer hover:bg-gray-600" onclick="sortRoster('mpg')">MPG${getSortIcon('mpg')}</th>
                    <th class="text-center p-2 cursor-pointer hover:bg-gray-600" onclick="sortRoster('total_value')">OVR${getSortIcon('total_value')}</th>
                    ${['PTS', 'REB', 'AST', 'STL', 'BLK', '3PM', 'FG%', 'FT%', 'TO'].map(cat => 
                        `<th class="text-center p-2 cursor-pointer hover:bg-gray-600" onclick="sortRoster('${cat}_z')">${cat}${getSortIcon(cat + '_z')}</th>`
                    ).join('')}
                </tr>
            </thead>
            <tbody>
                ${sortedPlayers.map((player, idx) => `
                    <tr class="${isDark ? 'border-b border-gray-700/50 hover:bg-gray-700/30' : 'border-b border-gray-200 hover:bg-gray-100'}">
                        <td class="p-2 font-bold">${idx + 1}</td>
                        <td class="p-2">
                            <div class="font-semibold">${player.name}</div>
                            <div class="text-xs ${isDark ? 'text-gray-500' : 'text-gray-600'}">${player.team}</div>
                        </td>
                        <td class="text-center p-2 text-xs">${player.position || '-'}</td>
                        <td class="text-center p-2">${player.games || 0}</td>
                        <td class="text-center p-2">${player.mpg || 0}</td>
                        <td class="text-center p-2 z-score-cell">
                            <div class="z-score-gradient" style="background-color: ${getZScoreColor(player.total_value || 0, isDark)};"></div>
                            <div class="z-score-text font-bold">${(player.total_value || 0).toFixed(2)}</div>
                        </td>
                        ${['PTS', 'REB', 'AST', 'STL', 'BLK', '3PM', 'FG%', 'FT%', 'TO'].map(cat => {
                            const zScore = player.z_scores?.[cat] || 0;
                            const statValue = cat === 'FG%' ? (player.fg_pct || 0).toFixed(3) : 
                                            cat === 'FT%' ? (player.ft_pct || 0).toFixed(3) :
                                            cat === '3PM' ? (player.tpm || 0) :
                                            (player[cat.toLowerCase()] || 0);
                            return `
                                <td class="text-center p-2 z-score-cell">
                                    <div class="z-score-gradient" style="background-color: ${getZScoreColor(zScore, isDark)};"></div>
                                    <div class="z-score-text font-semibold">${showStats ? statValue : zScore.toFixed(2)}</div>
                                </td>
                            `;
                        }).join('')}
                    </tr>
                `).join('')}
            </tbody>
        </table>
    `;
    document.getElementById('my-team-content').innerHTML = html;
}
