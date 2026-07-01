<template>
  <div class="min-h-screen flex relative overflow-hidden">
    <!-- 多真人对局：选座 overlay。未选座之前盖在最上层。 -->
    <div
      v-if="showSeatPicker"
      class="fixed inset-0 z-[100] flex items-center justify-center bg-black/85 backdrop-blur"
    >
      <div class="bg-game-panel border border-game-accent/40 rounded-xl p-8 max-w-md w-full mx-4 shadow-2xl">
        <h2 class="text-xl font-bold text-game-accent-light mb-2">选择你的座位</h2>
        <p class="text-sm text-gray-400 mb-6">
          本局有 {{ availableHumanSeats.length }} 个真人玩家位。每个人请在自己的浏览器选自己的座位。
        </p>
        <div class="grid grid-cols-3 gap-3">
          <button
            v-for="seat in availableHumanSeats"
            :key="seat"
            class="px-4 py-3 rounded-lg bg-game-bg-light hover:bg-game-accent/20 border border-game-accent/30 hover:border-game-accent text-white font-medium transition"
            @click="pickHumanSeat(seat)"
          >
            {{ seat }} 号
          </button>
        </div>
      </div>
    </div>

    <!-- Night Overlay with Breathing Effect -->
    <transition name="night-fade">
      <div v-if="gameState.phase === 'night' && !isMyTurnAction" 
           class="fixed inset-0 z-40 pointer-events-none night-overlay">
        <div class="absolute inset-0 bg-black/90 animate-night-breathe"></div>
        <!-- Starry effect -->
        <div class="absolute inset-0 overflow-hidden">
          <div v-for="i in 20" :key="i" 
               class="absolute w-1 h-1 bg-white/30 rounded-full animate-twinkle"
               :style="{
                 left: `${Math.random() * 100}%`,
                 top: `${Math.random() * 100}%`,
                 animationDelay: `${Math.random() * 3}s`
               }"></div>
        </div>
      </div>
    </transition>

    <!-- Role Action Announcement Overlay -->
    <transition name="announce-fade">
      <div v-if="gameState.current_action_role && !isMyTurnAction" 
           class="fixed inset-0 z-50 flex items-center justify-center pointer-events-none">
        <div class="text-center animate-role-announce">
          <div class="text-6xl mb-6">{{ getRoleAnnouncementIcon(gameState.current_action_role) }}</div>
          <h2 class="text-4xl font-bold text-white mb-4 text-shadow-lg">
            {{ gameState.current_action_message }}
          </h2>
          <div class="w-24 h-1 bg-gradient-to-r from-transparent via-game-accent to-transparent mx-auto animate-pulse"></div>
        </div>
      </div>
    </transition>
    <!-- Left Panel - Game Log -->
    <div class="w-80 flex-shrink-0 glass border-r border-game-border flex flex-col h-screen">
      <div class="p-4 border-b border-game-border flex-shrink-0">
        <h2 class="text-lg font-semibold text-white flex items-center">
          <span :class="['w-2 h-2 rounded-full mr-2', wsConnected ? 'bg-green-500 animate-pulse' : 'bg-red-500']"></span>
          游戏记录
        </h2>
      </div>
      
      <div class="flex-1 min-h-0 overflow-y-auto p-3 space-y-2" ref="logContainer">
        <div v-for="(log, index) in displayLogs" :key="index"
             :class="['rounded-xl text-sm transition-all', getLogClass(log)]">
          <!-- Phase/System logs -->
          <div v-if="log.type === 'phase' || log.type === 'system'" class="px-4 py-2 text-center">
            <span :class="getLogTextClass(log)">{{ log.content }}</span>
          </div>
          
          <!-- Death logs -->
          <div v-else-if="log.type === 'death'" class="px-4 py-3 flex items-center gap-3">
            <span class="text-2xl">💀</span>
            <span class="text-red-300 font-medium">{{ log.content }}</span>
          </div>
          
          <!-- Speech logs with avatar style -->
          <div v-else-if="log.type === 'speech'" class="p-3">
            <div class="flex items-start gap-3">
              <div class="w-8 h-8 rounded-full bg-gradient-to-br from-violet-500 to-purple-600 flex items-center justify-center text-white text-xs font-bold flex-shrink-0">
                {{ log.seat }}
              </div>
              <div class="flex-1 min-w-0">
                <div class="flex items-center gap-2 mb-1">
                  <span class="text-violet-400 text-xs font-medium">{{ log.seat }}号玩家</span>
                  <span class="text-slate-600 text-xs">发言</span>
                </div>
                <div class="bg-slate-800/50 rounded-xl rounded-tl-none px-3 py-2 text-slate-200 leading-relaxed">
                  {{ log.content }}
                </div>
              </div>
            </div>
          </div>
          
          <!-- Vote logs -->
          <div v-else-if="log.type === 'vote'" class="px-4 py-2 flex items-center gap-2">
            <span class="text-blue-400">🗳️</span>
            <span class="text-blue-300">{{ log.content }}</span>
          </div>
          
          <!-- Eliminate logs -->
          <div v-else-if="log.type === 'eliminate'" class="px-4 py-3 flex items-center gap-3 bg-gradient-to-r from-red-900/40 to-transparent">
            <span class="text-2xl">⚔️</span>
            <span class="text-red-300 font-semibold">{{ log.content }}</span>
          </div>
          
          <!-- End/Reveal logs -->
          <div v-else-if="log.type === 'end' || log.type === 'reveal'" class="px-4 py-3">
            <div class="flex items-center gap-2">
              <span class="text-xl">{{ log.type === 'end' ? '🏆' : '🎭' }}</span>
              <span :class="log.type === 'end' ? 'text-yellow-300 font-bold' : 'text-emerald-300'">{{ log.content }}</span>
            </div>
          </div>
          
          <!-- God mode logs -->
          <div v-else-if="!log.is_public" class="px-4 py-2 border-l-2 border-yellow-500">
            <span class="text-yellow-400 text-xs mr-2">👁️</span>
            <span class="text-yellow-200/80">{{ log.content }}</span>
          </div>
          
          <!-- Default -->
          <div v-else class="px-4 py-2">
            <span class="text-slate-300">{{ log.content }}</span>
          </div>
        </div>
      </div>
    </div>

    <!-- Center - Player Circle -->
    <div class="flex-1 relative overflow-hidden">
      <!-- Phase Header -->
      <div class="absolute top-4 left-1/2 transform -translate-x-1/2 z-10">
        <div class="glass rounded-full px-6 py-2 flex items-center space-x-4">
          <span :class="['w-3 h-3 rounded-full', gameState.phase === 'night' ? 'bg-purple-500' : 'bg-yellow-500']"></span>
          <span class="text-white font-medium">
            {{ phaseText }}
          </span>
          <span class="text-gray-400">|</span>
          <span class="text-game-accent-light">
            第 {{ gameState.day_count }} 天
          </span>
        </div>
      </div>

      <!-- Controls -->
      <div class="absolute top-4 right-4 z-10 flex items-center space-x-4">
        <!-- 上帝模式开关 -->
        <button v-if="godModeEnabled"
                @click="toggleGodMode"
                :class="[
                  'glass px-4 py-2 rounded-xl transition-colors',
                  godModeActive ? 'bg-yellow-600 text-white' : 'text-gray-400 hover:text-white'
                ]">
          👁️ {{ godModeActive ? '关闭上帝' : '上帝模式' }}
        </button>
        <button v-if="gameState.phase !== 'ended' && gameState.phase !== 'waiting'"
                @click="togglePause"
                class="glass px-4 py-2 rounded-xl text-white hover:bg-game-accent transition-colors">
          {{ gameState.paused ? '▶️ 继续' : '⏸️ 暂停' }}
        </button>
        <button v-if="gameState.phase !== 'ended' && gameState.phase !== 'waiting'"
                @click="terminateGame"
                class="glass px-4 py-2 rounded-xl text-red-200 hover:bg-red-700/80 hover:text-white transition-colors">
          终止本局
        </button>
        <div class="glass rounded-xl px-4 py-2 text-2xl font-bold text-white">
          {{ formatTime(timer) }}
        </div>
      </div>

      <!-- Player Circle -->
      <div class="absolute inset-0 flex items-center justify-center">
        <div class="relative w-[600px] h-[600px]">
          <!-- Vote Arrows SVG -->
          <svg v-if="gameState.phase === 'vote' && Object.keys(currentVotes).length > 0" 
               class="absolute inset-0 w-full h-full pointer-events-none z-10">
            <defs>
              <marker id="arrowhead" markerWidth="10" markerHeight="7" refX="9" refY="3.5" orient="auto">
                <polygon points="0 0, 10 3.5, 0 7" fill="#60a5fa" />
              </marker>
            </defs>
            <line v-for="(target, voter) in currentVotes" :key="`vote-${voter}-${target}`"
                  :x1="getVoteLineCoords(voter, target).x1"
                  :y1="getVoteLineCoords(voter, target).y1"
                  :x2="getVoteLineCoords(voter, target).x2"
                  :y2="getVoteLineCoords(voter, target).y2"
                  stroke="#60a5fa" 
                  stroke-width="2"
                  stroke-dasharray="5,5"
                  marker-end="url(#arrowhead)"
                  class="vote-arrow" />
          </svg>
          
          <!-- Players -->
          <div v-for="player in players" :key="player.seat"
               :style="getPlayerPosition(player)"
               class="absolute transform -translate-x-1/2 -translate-y-1/2 z-20">
            
            <!-- Vote Count Badge -->
            <div v-if="gameState.phase === 'vote' && voteCounts[player.seat]" 
                 class="absolute -top-2 -right-2 w-6 h-6 bg-red-500 rounded-full flex items-center justify-center text-white text-xs font-bold z-30 animate-bounce">
              {{ voteCounts[player.seat] }}
            </div>
            
            <!-- Speech Bubble -->
            <transition name="bubble">
              <div v-if="speechBubble.show && speechBubble.seat === player.seat"
                   class="absolute -top-16 left-1/2 -translate-x-1/2 bg-white text-gray-800 px-3 py-2 rounded-xl text-xs max-w-32 shadow-lg z-40">
                <div class="truncate">{{ speechBubble.content }}</div>
                <div class="absolute bottom-0 left-1/2 -translate-x-1/2 translate-y-full w-0 h-0 border-l-4 border-r-4 border-t-4 border-transparent border-t-white"></div>
              </div>
            </transition>
            
            <div :class="[
                   'w-20 h-20 rounded-full flex flex-col items-center justify-center cursor-pointer transition-all overflow-hidden',
                   player.alive ? 'bg-game-card border-2 shadow-lg' : 'bg-gray-800 opacity-50 grayscale',
                   getPlayerBorderClass(player),
                   selectedTarget === player.seat ? 'ring-4 ring-game-accent scale-110' : '',
                   selectedPair.includes(player.seat) ? 'ring-4 ring-pink-400 scale-110' : '',
                   gameState.waiting_for_human === player.seat ? 'ring-4 ring-yellow-500 animate-pulse' : '',
                   latestSpeaker === player.seat ? 'ring-4 ring-violet-500' : ''
                 ]"
                 @click="selectTarget(player)">
              <img v-if="player.avatar" 
                   :src="getAvatarUrl(player.avatar)" 
                   class="w-full h-full object-cover"
                   @error="handleImageError" />
              <div v-else class="text-2xl">{{ getPlayerIcon(player) }}</div>
            </div>
            <div class="text-center mt-2">
              <div class="text-sm text-white font-medium">{{ player.seat }}号</div>
              <div v-if="!player.alive" class="text-xs text-red-400">💀 出局</div>
              <div v-else-if="player.seat === mySeat" class="text-xs text-game-accent-light font-medium">你</div>
            </div>
          </div>
          
          <!-- Center Vote Summary -->
          <div v-if="gameState.phase === 'vote' && Object.keys(currentVotes).length > 0"
               class="absolute top-1/2 left-1/2 -translate-x-1/2 -translate-y-1/2 bg-slate-900/90 backdrop-blur-sm px-6 py-4 rounded-2xl border border-slate-700">
            <div class="text-center">
              <div class="text-sm text-slate-400 mb-2">当前票数</div>
              <div class="flex flex-wrap gap-2 justify-center">
                <div v-for="(count, target) in voteCounts" :key="target"
                     class="px-3 py-1 bg-blue-600/30 border border-blue-500/50 rounded-full text-blue-300 text-sm">
                  {{ target }}号: {{ count }}票
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>

      <!-- Start Game Button (if waiting) -->
      <div v-if="gameState.phase === 'waiting'" class="absolute bottom-8 left-1/2 transform -translate-x-1/2">
        <button @click="startGame" 
                class="px-8 py-4 bg-game-accent hover:bg-game-accent-light rounded-xl text-white text-xl font-bold transition-colors">
          开始游戏
        </button>
      </div>

      <!-- Winner Announcement with Afterlife Review -->
      <div v-if="gameState.winner" class="absolute inset-0 flex items-center justify-center bg-black/80 z-20">
        <div class="glass rounded-2xl p-8 text-center max-w-2xl w-full mx-4 max-h-[90vh] overflow-y-auto">
          <div class="text-6xl mb-4">
            {{ gameState.winner === '手动终止' ? '⛔' : gameState.winner.includes('狼人') ? '🐺' : '🎉' }}
          </div>
          <h2 class="text-3xl font-bold text-white mb-4">游戏结束</h2>
          <p class="text-2xl mb-6" :class="gameState.winner.includes('狼人') ? 'text-red-400' : 'text-green-400'">
            {{ gameState.winner === '手动终止' ? '本局已手动终止' : `${gameState.winner} 获胜！` }}
          </p>

          <div class="mb-6 rounded-xl border border-game-border bg-slate-950/40 p-4 text-left">
            <div class="mb-2 text-sm text-slate-400">我的关键事件</div>
            <div v-if="myPublicRoleEvents.length > 0" class="space-y-2">
              <div v-for="(event, index) in myPublicRoleEvents" :key="`${index}-${event}`"
                   class="rounded-lg bg-black/30 px-3 py-2">
                <div class="text-sm text-slate-200">{{ event }}</div>
                <div v-if="explainPublicEvent(event)" class="mt-1 text-xs text-slate-400">
                  {{ explainPublicEvent(event) }}
                </div>
              </div>
            </div>
            <div v-else class="text-sm text-slate-500">本局没有与你直接相关的公开关键事件</div>
          </div>
          
          <!-- Afterlife Review Button -->
          <button v-if="!showAfterlife" @click="loadAfterlifeReview"
                  class="mb-6 px-6 py-3 bg-purple-600 hover:bg-purple-500 rounded-xl text-white font-medium transition-colors">
            👻 查看冥界复盘
          </button>
          
          <!-- Afterlife Review Content -->
          <div v-if="showAfterlife && phantomActions.length > 0" 
               class="mt-4 p-4 bg-purple-900/30 rounded-xl border border-purple-700 text-left">
            <h3 class="text-lg font-bold text-purple-300 mb-4 flex items-center">
              <span class="text-2xl mr-2">👻</span>
              冥界复盘 - 如果他们没有死...
            </h3>
            <div class="space-y-3">
              <div v-for="(action, index) in phantomActions" :key="index"
                   class="p-3 bg-black/30 rounded-lg border-l-4 border-purple-500">
                <div class="flex items-center justify-between mb-1">
                  <span class="text-purple-400 font-medium">
                    第{{ action.night }}夜 - {{ action.role }}({{ action.seat }}号)
                  </span>
                </div>
                <p class="text-gray-300">{{ action.decision }}</p>
              </div>
            </div>
          </div>
          <div v-else-if="showAfterlife" class="mt-4 text-gray-500">
            本局游戏没有冥界记录
          </div>
          
          <button @click="$router.push('/')" 
                  class="mt-6 px-8 py-3 bg-game-accent hover:bg-game-accent-light rounded-xl text-white font-medium transition-colors">
            返回首页
          </button>
        </div>
      </div>

      <!-- God Mode Password Modal -->
      <div v-if="showGodModeModal" class="absolute inset-0 flex items-center justify-center bg-black/70 z-30">
        <div class="glass rounded-2xl p-6 w-80">
          <h3 class="text-xl font-bold text-white mb-4 flex items-center">
            👁️ 上帝模式验证
          </h3>
          <p class="text-sm text-gray-400 mb-4">
            请输入上帝模式密码以查看所有隐藏信息
          </p>
          <input type="password" v-model="godModePassword" 
                 placeholder="输入密码..."
                 @keyup.enter="verifyGodModePassword"
                 class="w-full bg-game-dark border border-game-border rounded-lg px-4 py-3 text-white 
                        focus:border-game-accent focus:outline-none mb-4">
          <div class="flex space-x-3">
            <button @click="showGodModeModal = false; godModePassword = ''" 
                    class="flex-1 py-2 bg-gray-600 hover:bg-gray-500 rounded-lg text-white">
              取消
            </button>
            <button @click="verifyGodModePassword" 
                    class="flex-1 py-2 bg-yellow-600 hover:bg-yellow-500 rounded-lg text-white">
              确认
            </button>
          </div>
        </div>
      </div>
    </div>

    <!-- Right Panel - Player Info & Actions -->
    <div class="w-80 flex-shrink-0 glass border-l border-game-border flex flex-col h-screen">
      <!-- My Role Card -->
      <div v-if="myRole" class="p-4 border-b border-game-border flex-shrink-0">
        <div class="bg-game-accent/20 rounded-xl p-4">
          <div class="flex items-center mb-3">
            <span class="text-4xl mr-3">{{ getRoleIcon(myRole.role) }}</span>
            <div>
              <h3 class="text-xl font-bold text-white">{{ myRole.role }}</h3>
              <p :class="['text-sm', myRole.camp === '好人阵营' ? 'text-green-400' : 'text-red-400']">
                {{ myRole.camp }}
              </p>
            </div>
          </div>
          
          <!-- Role-specific info -->
          <div v-if="myRole.role === '女巫'" class="text-sm text-gray-300 space-y-1">
            <p>解药：{{ myRole.has_heal ? '✅ 有' : '❌ 无' }}</p>
            <p>毒药：{{ myRole.has_poison ? '✅ 有' : '❌ 无' }}</p>
          </div>
          <div v-if="myRole.role === '预言家' && myRole.seer_results" class="text-sm text-gray-300">
            <p class="font-medium mb-1">查验结果：</p>
            <div v-for="(result, seat) in myRole.seer_results" :key="seat">
              {{ seat }}号：<span :class="result === '狼人' ? 'text-red-400' : 'text-green-400'">{{ result }}</span>
            </div>
          </div>
          <div v-if="myRole.role === '狐狸'" class="text-sm text-gray-300 space-y-1">
            <p>能力状态：{{ myRole.fox_power_active ? '✅ 可继续嗅探' : '❌ 已失效' }}</p>
            <div v-if="myRole.fox_checks && Object.keys(myRole.fox_checks).length > 0">
              <p class="font-medium mb-1">嗅探结果：</p>
              <div v-for="(result, seat) in myRole.fox_checks" :key="seat">
                围绕 {{ seat }}号：<span :class="result === '有狼人' ? 'text-red-400' : 'text-green-400'">{{ result }}</span>
              </div>
            </div>
          </div>
          <div v-if="myRole.role === '天使'" class="text-sm text-gray-300 space-y-1">
            <p>开局胜利条件：{{ myRole.angel_active ? '✅ 仍可触发' : '❌ 已失效' }}</p>
          </div>
          <div v-if="myRole.role === '长老'" class="text-sm text-gray-300 space-y-1">
            <p>剩余生命层数：{{ myRole.elder_lives ?? 0 }}</p>
          </div>
          <div v-if="myRole.role === '狼王'" class="text-sm text-gray-300 space-y-1">
            <p>出局可开枪：被票出/被刀/被枪 ✅，被毒/最后一狼 ❌</p>
          </div>
          <div v-if="myRole.role === '白狼王'" class="text-sm text-gray-300 space-y-1">
            <p>自爆状态：{{ myRole.white_wolf_exploded ? '❌ 已自爆' : '✅ 仍可自爆' }}</p>
            <p class="text-xs text-slate-400">仅白天发言时可自爆带走一人，自爆后白天提前结束。</p>
          </div>
          <div v-if="myRole.role === '狼美人'" class="text-sm text-gray-300 space-y-1">
            <p>上次魅惑：{{ myRole.charm_target ? `${myRole.charm_target}号` : '无' }}</p>
            <p class="text-xs text-slate-400">不能连续两晚选同一人；被票/被枪出局时该玩家陪葬。</p>
          </div>
        </div>
      </div>

      <!-- Action Panel -->
      <div class="flex-1 min-h-0 overflow-y-auto p-4">
        <div class="mb-6 rounded-2xl border border-game-border bg-slate-950/40 p-4">
          <div class="mb-3 flex items-center justify-between">
            <h3 class="text-lg font-semibold text-white">公开局势</h3>
            <span class="text-xs text-slate-400">第{{ displayDaySummary.day || gameState.day_count }}天</span>
          </div>

          <div class="space-y-4 text-sm">
            <div>
              <div class="mb-2 text-slate-400">身份跳法</div>
              <div v-if="claimEntries.length > 0" class="flex flex-wrap gap-2">
                <div v-for="entry in claimEntries" :key="entry.role"
                     class="rounded-full border border-violet-700/40 bg-violet-950/40 px-3 py-1 text-violet-200">
                  {{ entry.role }}: {{ entry.seatsText }}
                </div>
              </div>
              <div v-else class="text-slate-500">暂无公开跳身份</div>
            </div>

            <div>
              <div class="mb-2 text-slate-400">票型</div>
              <div v-if="voteCountEntries.length > 0" class="flex flex-wrap gap-2">
                <div v-for="entry in voteCountEntries" :key="entry.seat"
                     class="rounded-full border border-blue-700/40 bg-blue-950/40 px-3 py-1 text-blue-200">
                  {{ entry.seat }}号 {{ entry.count }}票
                </div>
              </div>
              <div v-else class="text-slate-500">当前还没有公开投票</div>
            </div>

            <div>
              <div class="mb-2 text-slate-400">压力榜</div>
              <div v-if="pressureBoard.length > 0" class="space-y-2">
                <div v-for="item in pressureBoard" :key="item.seat"
                     class="flex items-center justify-between rounded-xl bg-slate-900/60 px-3 py-2">
                  <div class="text-slate-200">
                    {{ item.seat }}号
                    <span v-if="item.claimed_role" class="ml-2 text-xs text-violet-300">跳{{ item.claimed_role }}</span>
                  </div>
                  <div class="text-xs text-slate-400">
                    发言点名 {{ item.mentions }} / 票数 {{ item.votes }}
                  </div>
                </div>
              </div>
              <div v-else class="text-slate-500">暂无压力数据</div>
            </div>

            <div>
              <div class="mb-2 text-slate-400">关键事件</div>
              <div v-if="publicRoleEvents.length > 0" class="space-y-2">
                <div v-for="(event, index) in publicRoleEvents" :key="`${index}-${event}`"
                     class="rounded-xl bg-slate-900/60 px-3 py-2">
                  <div class="text-slate-200">{{ event }}</div>
                  <div v-if="explainPublicEvent(event)" class="mt-1 text-xs text-slate-400">
                    {{ explainPublicEvent(event) }}
                  </div>
                </div>
              </div>
              <div v-else class="text-slate-500">暂无关键角色事件</div>
            </div>
          </div>
        </div>

        <h3 class="text-lg font-semibold text-white mb-4">行动面板</h3>
        
        <!-- Waiting for action -->
        <div v-if="pendingAction && pendingAction.seat === mySeat" class="space-y-4">
          <div class="text-game-accent-light font-medium">{{ pendingAction.message }}</div>
          
          <!-- Speech input -->
          <div v-if="pendingAction.action_type === 'speech'">
            <textarea v-model="speechInput"
                      placeholder="输入你的发言..."
                      class="w-full bg-game-dark border border-game-border rounded-lg px-3 py-2
                             text-white text-sm resize-none h-32 focus:border-game-accent focus:outline-none">
            </textarea>
            <button @click="submitSpeech"
                    class="w-full mt-2 py-3 bg-game-accent hover:bg-game-accent-light
                           rounded-lg text-white font-medium transition-colors">
              发送发言
            </button>

            <!-- 白狼王自爆面板（仅当后端在 options 里允许时显示） -->
            <div v-if="pendingAction.options?.can_self_explode" class="mt-4 rounded-xl border border-red-700/50 bg-red-950/30 p-3">
              <div class="text-sm text-red-300 font-medium mb-2">🐺 白狼王自爆</div>
              <div class="text-xs text-red-200/80 mb-2">
                自爆将立刻带走选定玩家，白天提前结束直接进入夜晚。慎用。
              </div>
              <select v-model.number="selectedExplodeTarget"
                      class="w-full bg-game-dark border border-game-border rounded-lg px-3 py-2 text-white text-sm mb-2 focus:border-red-500 focus:outline-none">
                <option :value="null">— 选择带走目标 —</option>
                <option v-for="seat in (pendingAction.options.self_explode_candidates || [])"
                        :key="`explode-${seat}`" :value="seat">{{ seat }}号</option>
              </select>
              <button @click="submitWhiteWolfExplode"
                      :disabled="!selectedExplodeTarget"
                      :class="[
                        'w-full py-2 rounded-lg text-white text-sm font-medium transition-colors',
                        selectedExplodeTarget ? 'bg-red-600 hover:bg-red-500' : 'bg-gray-600 cursor-not-allowed'
                      ]">
                💥 自爆带走 {{ selectedExplodeTarget ? selectedExplodeTarget + '号' : '...' }}
              </button>
            </div>
          </div>

          <!-- Cupid pair selection -->
          <div v-else-if="pendingAction.action_type === 'cupid'">
            <div class="text-sm text-gray-400 mb-2">
              请在左侧圆圈中选择两名玩家成为情侣
            </div>
            <div class="text-white mb-2">
              已选择：
              <span v-if="selectedPair.length">{{ selectedPair.map((seat) => `${seat}号`).join('、') }}</span>
              <span v-else class="text-gray-500">暂未选择</span>
            </div>
            <button @click="submitCupidPair"
                    :disabled="selectedPair.length !== 2"
                    :class="[
                      'w-full py-3 rounded-lg text-white font-medium transition-colors',
                      selectedPair.length === 2 ? 'bg-pink-600 hover:bg-pink-500' : 'bg-gray-600 cursor-not-allowed'
                    ]">
              💘 确认连接
            </button>
          </div>
          
          <!-- Target selection -->
          <div v-else-if="needsTargetSelection">
            <div class="text-sm text-gray-400 mb-2">
              请在左侧圆圈中选择目标玩家
            </div>
            <div v-if="selectedTarget" class="text-white mb-2">
              已选择：{{ selectedTarget }}号
            </div>
            <button @click="submitTargetAction" 
                    :disabled="!selectedTarget"
                    :class="[
                      'w-full py-3 rounded-lg text-white font-medium transition-colors',
                      selectedTarget ? 'bg-game-accent hover:bg-game-accent-light' : 'bg-gray-600 cursor-not-allowed'
                    ]">
              确认选择
            </button>
            <button v-if="canSkip" @click="submitSkip" 
                    class="w-full mt-2 py-2 bg-gray-600 hover:bg-gray-500 rounded-lg text-white text-sm">
              跳过
            </button>
          </div>

          <div v-else-if="pendingAction.action_type === 'scapegoat'">
            <div class="text-sm text-gray-400 mb-2">
              请选择下一天仍然保有投票权的玩家（可多选）
            </div>
            <div class="space-y-2">
              <button
                v-for="seat in pendingAction.options.candidates || []"
                :key="`scapegoat-${seat}`"
                @click="toggleAllowedVoter(seat)"
                :class="[
                  'w-full rounded-lg border px-3 py-2 text-left transition-colors',
                  selectedAllowedVoters.includes(seat)
                    ? 'border-game-accent bg-game-accent/20 text-white'
                    : 'border-game-border bg-game-dark text-gray-300'
                ]"
              >
                {{ seat }}号
              </button>
            </div>
            <button
              @click="submitScapegoatChoice"
              :disabled="selectedAllowedVoters.length === 0"
              :class="[
                'w-full mt-3 py-3 rounded-lg text-white font-medium transition-colors',
                selectedAllowedVoters.length > 0 ? 'bg-game-accent hover:bg-game-accent-light' : 'bg-gray-600 cursor-not-allowed'
              ]"
            >
              确认名单
            </button>
          </div>
          
          <!-- Witch heal -->
          <div v-else-if="pendingAction.action_type === 'witch_heal'">
            <div class="text-white mb-2">
              今晚 {{ pendingAction.options.victim }}号 被刀
            </div>
            <div class="flex space-x-2">
              <button @click="submitWitchHeal(true)" 
                      class="flex-1 py-3 bg-green-600 hover:bg-green-500 rounded-lg text-white">
                使用解药
              </button>
              <button @click="submitWitchHeal(false)" 
                      class="flex-1 py-3 bg-gray-600 hover:bg-gray-500 rounded-lg text-white">
                不救
              </button>
            </div>
          </div>
          
          <!-- Hunter shoot -->
          <div v-else-if="pendingAction.action_type === 'hunter'">
            <div class="text-sm text-gray-400 mb-2">
              你是猎人，可以开枪带走一人
            </div>
            <div v-if="selectedTarget" class="text-white mb-2">
              已选择：{{ selectedTarget }}号
            </div>
            <button @click="submitTargetAction"
                    :disabled="!selectedTarget"
                    :class="[
                      'w-full py-3 rounded-lg text-white font-medium transition-colors',
                      selectedTarget ? 'bg-red-600 hover:bg-red-500' : 'bg-gray-600 cursor-not-allowed'
                    ]">
              开枪
            </button>
            <button @click="submitSkip"
                    class="w-full mt-2 py-2 bg-gray-600 hover:bg-gray-500 rounded-lg text-white text-sm">
              不开枪
            </button>
          </div>

          <!-- Wolf King shoot -->
          <div v-else-if="pendingAction.action_type === 'wolf_king'">
            <div class="text-sm text-gray-400 mb-2">
              你是狼王，被出局可以开枪带走一人
            </div>
            <div v-if="selectedTarget" class="text-white mb-2">
              已选择：{{ selectedTarget }}号
            </div>
            <button @click="submitTargetAction"
                    :disabled="!selectedTarget"
                    :class="[
                      'w-full py-3 rounded-lg text-white font-medium transition-colors',
                      selectedTarget ? 'bg-red-600 hover:bg-red-500' : 'bg-gray-600 cursor-not-allowed'
                    ]">
              开枪
            </button>
            <button @click="submitSkip"
                    class="w-full mt-2 py-2 bg-gray-600 hover:bg-gray-500 rounded-lg text-white text-sm">
              不开枪
            </button>
          </div>
        </div>
        
        <!-- Waiting for others -->
        <div v-else-if="gameState.waiting_for_human" class="text-center py-8">
          <div class="text-6xl mb-4">⏳</div>
          <p class="text-gray-400">等待 {{ gameState.waiting_for_human }}号 玩家行动...</p>
        </div>
        
        <!-- No action needed -->
        <div v-else class="text-center py-8">
          <div class="text-6xl mb-4">👀</div>
          <p class="text-gray-400">观察局势中...</p>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, onMounted, onUnmounted, watch, nextTick } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { gameApi, GameWebSocket, getAvatarUrl } from '@/api'
import { buildDaySummary } from '@/gamePlay'
import {
  buildSpeechBubble,
  canSelectTarget,
  formatCountdown as formatTime,
  getLogClass as getLogClassName,
  getLogTextClass as getLogTextClassName,
  getPhaseText,
  getPlayerBorderClass as getPlayerBorderClassName,
  getPlayerIcon as getPlayerIconName,
  getPlayerPositionStyle,
  getRoleAnnouncementIcon,
  getRoleIcon,
  getVoteLineCoords as buildVoteLineCoords,
} from '@/gamePlayUi'
import { applyRoleResult, fetchInitialPlayerContext } from '@/gameRealtime'
import { explainPublicEvent, extractPublicRoleEvents } from '@/gameReview'
import { buildGodModeDisplayState, fetchAfterlifeActions, fetchGodModeBundle } from '@/gameSpectator'
import {
  applyActionRequiredEvent,
  applyConnectedEvent,
  applyStateEvent,
  closeGodModePanel,
  refreshGodModeBundle,
  scrollLogToBottom,
  toggleScapegoatSeatSelection,
} from '@/gameSession'

const route = useRoute()
const router = useRouter()
const gameId = computed(() => route.params.gameId)
const seatFromRoute = computed(() => {
  const raw = route.params.seat
  const n = Number(raw)
  return Number.isInteger(n) && n > 0 ? n : null
})
const availableHumanSeats = ref([])

// Game state
const gameState = ref({
  phase: 'waiting',
  day_count: 0,
  night_count: 0,
  paused: false,
  winner: null,
  waiting_for_human: null,
  human_action_type: null,
  human_action_options: {},
  current_action_role: null,
  current_action_message: null,
  day_summary: {
    day: 0,
    phase: 'waiting',
    claims: {},
    vote_map: {},
    vote_counts: {},
    pressure_board: [],
  },
})
const players = ref([])
// 对局开局时冻结的总座位数。座位坐标用这个算，不用 players.length——
// 后者是派生值，任何过滤都会让座位角度漂移（roadmap #25）。
const totalPlayers = ref(0)
const gameLogs = ref([])
const myRole = ref(null)
const mySeat = ref(null)
const showSeatPicker = computed(
  () => availableHumanSeats.value.length > 1 && mySeat.value == null,
)
const pickHumanSeat = (seat) => {
  // 替换 URL，触发 GamePlay 重新初始化（onMounted 再跑一遍 fetchInitialPlayerContext）
  router.replace(`/game/${gameId.value}/${seat}`).then(() => {
    window.location.reload()
  })
}
const pendingAction = ref(null)
const timer = ref(120)
const wsConnected = ref(false)

// Action state
const selectedTarget = ref(null)
const selectedPair = ref([])
const selectedAllowedVoters = ref([])
const speechInput = ref('')

// 上帝模式
const godModeEnabled = ref(false)  // 本局游戏是否启用了上帝模式
const godModeActive = ref(false)   // 当前是否激活上帝视角
const godModePassword = ref('')    // 用户输入的密码
const showGodModeModal = ref(false)
const godModeLogs = ref([])        // 上帝模式日志（包含私密信息）
const godModePlayers = ref([])     // 上帝模式玩家信息

// 冥界复盘
const showAfterlife = ref(false)
const phantomActions = ref([])

// 投票可视化
const currentVotes = ref({})  // voter -> target
const voteCounts = ref({})    // target -> count
const latestSpeaker = ref(null)  // 当前发言者（用于气泡显示）
const speechBubble = ref({ show: false, seat: null, content: '' })

// WebSocket
let gameWs = null
let timerInterval = null
const logContainer = ref(null)

// Computed
const phaseText = computed(() => getPhaseText(gameState.value.phase))
const isMyTurnAction = computed(() => (
  Boolean(pendingAction.value) && pendingAction.value.seat === mySeat.value
))

const needsTargetSelection = computed(() => {
  if (!pendingAction.value) return false
  const type = pendingAction.value.action_type
  return ['guard', 'seer', 'fox', 'wolf', 'vote', 'witch_poison', 'beauty'].includes(type)
})

const canSkip = computed(() => {
  if (!pendingAction.value) return false
  return ['witch_poison', 'beauty'].includes(pendingAction.value.action_type)
})

const selectedExplodeTarget = ref(null)

// 显示的日志（根据上帝模式状态切换）
const displayLogs = computed(() => {
  if (godModeActive.value && godModeLogs.value.length > 0) {
    return godModeLogs.value
  }
  return gameLogs.value
})

const displayDaySummary = computed(() => (
  buildDaySummary(gameState.value.day_summary, gameState.value.day_count, gameState.value.phase)
))

const claimEntries = computed(() => {
  const claims = displayDaySummary.value.claims || {}
  return Object.entries(claims)
    .filter(([, seats]) => Array.isArray(seats) && seats.length > 0)
    .map(([role, seats]) => ({
      role,
      seatsText: seats.map((seat) => `${seat}号`).join('、'),
    }))
})

const voteCountEntries = computed(() => {
  const counts = displayDaySummary.value.vote_counts || {}
  return Object.entries(counts)
    .map(([seat, count]) => ({ seat: Number(seat), count: Number(count) }))
    .sort((a, b) => b.count - a.count || a.seat - b.seat)
})

const pressureBoard = computed(() => displayDaySummary.value.pressure_board || [])
const publicRoleEvents = computed(() => extractPublicRoleEvents(displayLogs.value, { limit: 6 }))
const myPublicRoleEvents = computed(() => {
  if (!mySeat.value) return []
  const seatTag = `${mySeat.value}号`
  return publicRoleEvents.value.filter((event) => event.includes(seatTag))
})

// Methods
const getLogClass = (log) => getLogClassName(log.type)

const getLogTextClass = (log) => getLogTextClassName(log.type)

// 按 seat 而不是数组 index 算位置：座位号是稳定的，数组顺序不应假定连续。
const getPlayerPosition = (player) => {
  const total = totalPlayers.value || players.value.length || 12
  return getPlayerPositionStyle(player.seat - 1, total)
}

const getVoteLineCoords = (voter, target) => {
  const total = totalPlayers.value || players.value.length || 12
  return buildVoteLineCoords(voter, target, total)
}

const handleImageError = (e) => {
  e.target.style.display = 'none'
}

const getPlayerIcon = (player) => getPlayerIconName(player, mySeat.value)

const getPlayerBorderClass = (player) => getPlayerBorderClassName(player, mySeat.value)

const loadAfterlifeReview = async () => {
  try {
    phantomActions.value = await fetchAfterlifeActions(gameApi, gameId.value)
    showAfterlife.value = true
  } catch (error) {
    console.error('加载冥界复盘失败：', error)
    showAfterlife.value = true
  }
}

const selectTarget = (player) => {
  if (pendingAction.value?.action_type === 'cupid') {
    if (!player.alive) return
    const candidates = pendingAction.value.options?.candidates || []
    if (candidates.length > 0 && !candidates.includes(player.seat)) return
    if (selectedPair.value.includes(player.seat)) {
      selectedPair.value = selectedPair.value.filter((seat) => seat !== player.seat)
      return
    }
    selectedPair.value = [...selectedPair.value.slice(-1), player.seat]
    return
  }
  if (!canSelectTarget(player, mySeat.value, pendingAction.value, needsTargetSelection.value)) return
  selectedTarget.value = player.seat
}

const submitSpeech = () => {
  if (!speechInput.value.trim()) return
  
  gameWs?.sendAction({ content: speechInput.value })
  speechInput.value = ''
}

const submitTargetAction = () => {
  if (!selectedTarget.value) return
  
  gameWs?.sendAction({ target: selectedTarget.value })
  selectedTarget.value = null
}

const submitCupidPair = () => {
  if (selectedPair.value.length !== 2) return
  gameWs?.sendAction({ pair: selectedPair.value })
  selectedPair.value = []
}

const toggleAllowedVoter = (seat) => {
  toggleScapegoatSeatSelection(pendingAction, selectedAllowedVoters, seat)
}

const submitScapegoatChoice = () => {
  if (selectedAllowedVoters.value.length === 0) return
  gameWs?.sendAction({ allowed_voters: selectedAllowedVoters.value })
  selectedAllowedVoters.value = []
}

const submitSkip = () => {
  gameWs?.sendAction({ target: null })
  selectedTarget.value = null
}

const submitWitchHeal = (useHeal) => {
  gameWs?.sendAction({ use_heal: useHeal })
}

const submitWhiteWolfExplode = () => {
  if (!selectedExplodeTarget.value) return
  gameWs?.sendAction({ self_explode: true, target: selectedExplodeTarget.value })
  selectedExplodeTarget.value = null
  speechInput.value = ''
}

const togglePause = async () => {
  try {
    if (gameState.value.paused) {
      await gameApi.resume(gameId.value)
    } else {
      await gameApi.pause(gameId.value)
    }
    gameState.value.paused = !gameState.value.paused
  } catch (error) {
    console.error('切换暂停状态失败：', error)
  }
}

const terminateGame = async () => {
  if (!window.confirm('确定要终止本局游戏吗？当前对局会直接结束并进入结算状态。')) return
  try {
    await gameApi.terminate(gameId.value)
  } catch (error) {
    console.error('终止游戏失败：', error)
    alert('终止游戏失败')
  }
}

const startGame = async () => {
  try {
    await gameApi.start(gameId.value)
  } catch (error) {
    console.error('开始游戏失败：', error)
  }
}

// 上帝模式相关方法
const toggleGodMode = () => {
  if (godModeActive.value) {
    closeGodModePanel(godModeActive, godModeLogs, godModePlayers, showGodModeModal)
  } else {
    showGodModeModal.value = true
  }
}

const verifyGodModePassword = async () => {
  try {
    const res = await gameApi.verifyGodMode(gameId.value, godModePassword.value)
    if (res.data.success) {
      const nextState = buildGodModeDisplayState(true)
      godModeActive.value = nextState.active
      showGodModeModal.value = nextState.showPasswordModal
      await loadGodModeData()
    } else {
      alert(res.data.message || '密码错误')
    }
  } catch (error) {
    console.error('验证上帝模式失败：', error)
    alert('验证失败')
  }
}

const loadGodModeData = async () => {
  try {
    await refreshGodModeBundle(gameApi, gameId.value, godModePassword.value, godModeLogs, godModePlayers, logContainer)
  } catch (error) {
    console.error('加载上帝模式数据失败：', error)
  }
}

// 定时刷新上帝模式数据
let godModeRefreshInterval = null

const scrollToBottom = () => scrollLogToBottom(logContainer)

// WebSocket handlers
const handleWsConnected = (data) => {
  applyConnectedEvent(data, {
    wsConnected,
    mySeat,
    myRole,
    gameState,
    players,
    gameLogs,
    godModeEnabled,
    pendingAction,
    logContainer,
  })
}

const handleWsState = (data) => {
  applyStateEvent(data, {
    mySeat,
    gameState,
    players,
    gameLogs,
    pendingAction,
    selectedAllowedVoters,
    timer,
    currentVotes,
    voteCounts,
    godModeActive,
    loadGodModeData,
    speechBubble,
    latestSpeaker,
    logContainer,
  })
}

const handleWsActionRequired = (data) => {
  applyActionRequiredEvent(data, mySeat, pendingAction, selectedAllowedVoters, timer)
}

const handleWsRole = (data) => {
  myRole.value = data
}

const handleWsSeerResult = (data) => {
  myRole.value = applyRoleResult(myRole.value, data, 'seer')
}

const handleWsFoxResult = (data) => {
  myRole.value = applyRoleResult(myRole.value, data, 'fox')
}

// 监听上帝模式状态变化
watch(godModeActive, (active) => {
  if (active) {
    // 启动定时刷新
    godModeRefreshInterval = setInterval(() => {
      if (godModeActive.value) {
        loadGodModeData()
      }
    }, 3000)
  } else {
    // 停止定时刷新
    if (godModeRefreshInterval) {
      clearInterval(godModeRefreshInterval)
      godModeRefreshInterval = null
    }
  }
})

watch(
  () => pendingAction.value?.action_type,
  () => {
    selectedTarget.value = null
    selectedPair.value = []
  },
)

// Initialize
onMounted(async () => {
  try {
    const initialContext = await fetchInitialPlayerContext(
      gameApi, gameId.value, seatFromRoute.value,
    )
    players.value = initialContext.players
    // 冻结一次；后续 WS state 推送不再覆盖 totalPlayers
    totalPlayers.value = initialContext.players.length
    mySeat.value = initialContext.mySeat
    myRole.value = initialContext.myRole
    availableHumanSeats.value = initialContext.humanSeats || []

    // 单真人时把 URL 补齐成 /game/:id/:seat，便于刷新或分享
    if (mySeat.value && !seatFromRoute.value) {
      router.replace(`/game/${gameId.value}/${mySeat.value}`)
    }
  } catch (error) {
    console.error('加载初始状态失败：', error)
  }
  
  if (mySeat.value) {
    gameWs = new GameWebSocket(gameId.value, mySeat.value, {
      onConnected: handleWsConnected,
      onState: handleWsState,
      onActionRequired: handleWsActionRequired,
      onRole: handleWsRole,
      onSeerResult: handleWsSeerResult,
      onFoxResult: handleWsFoxResult,
      onDisconnect: () => { wsConnected.value = false },
    })
    gameWs.connect()
  }
  
  // Timer
  timerInterval = setInterval(() => {
    if (pendingAction.value && !gameState.value.paused && timer.value > 0) {
      timer.value--
    }
  }, 1000)
})

onUnmounted(() => {
  if (gameWs) {
    gameWs.close()
  }
  if (timerInterval) {
    clearInterval(timerInterval)
  }
  if (godModeRefreshInterval) {
    clearInterval(godModeRefreshInterval)
  }
})
</script>

<style scoped>
/* Night overlay breathing animation */
@keyframes night-breathe {
  0%, 100% { opacity: 0.85; }
  50% { opacity: 0.95; }
}

.animate-night-breathe {
  animation: night-breathe 4s ease-in-out infinite;
}

/* Twinkle stars */
@keyframes twinkle {
  0%, 100% { opacity: 0.2; transform: scale(1); }
  50% { opacity: 0.8; transform: scale(1.5); }
}

.animate-twinkle {
  animation: twinkle 2s ease-in-out infinite;
}

/* Role announcement animation */
@keyframes role-announce {
  0% { opacity: 0; transform: scale(0.8) translateY(20px); }
  20% { opacity: 1; transform: scale(1.1) translateY(0); }
  30% { transform: scale(1) translateY(0); }
  80% { opacity: 1; transform: scale(1) translateY(0); }
  100% { opacity: 0.8; transform: scale(1) translateY(0); }
}

.animate-role-announce {
  animation: role-announce 2s ease-out forwards;
}

/* Night fade transition */
.night-fade-enter-active,
.night-fade-leave-active {
  transition: opacity 1s ease;
}

.night-fade-enter-from,
.night-fade-leave-to {
  opacity: 0;
}

/* Announce fade transition */
.announce-fade-enter-active {
  transition: all 0.5s ease-out;
}

.announce-fade-leave-active {
  transition: all 0.3s ease-in;
}

.announce-fade-enter-from {
  opacity: 0;
  transform: scale(0.9);
}

.announce-fade-leave-to {
  opacity: 0;
  transform: scale(1.1);
}

/* Text shadow for readability */
.text-shadow-lg {
  text-shadow: 0 4px 20px rgba(0, 0, 0, 0.8), 0 2px 10px rgba(0, 0, 0, 0.6);
}

/* Night overlay gradient */
.night-overlay::after {
  content: '';
  position: absolute;
  inset: 0;
  background: radial-gradient(ellipse at center, transparent 0%, rgba(0, 0, 0, 0.3) 100%);
  pointer-events: none;
}

/* Speech bubble transition */
.bubble-enter-active {
  transition: all 0.3s cubic-bezier(0.34, 1.56, 0.64, 1);
}

.bubble-leave-active {
  transition: all 0.2s ease-in;
}

.bubble-enter-from {
  opacity: 0;
  transform: translateX(-50%) translateY(10px) scale(0.8);
}

.bubble-leave-to {
  opacity: 0;
  transform: translateX(-50%) translateY(-10px) scale(0.8);
}

/* Vote arrow animation */
@keyframes vote-dash {
  to {
    stroke-dashoffset: -20;
  }
}

.vote-arrow {
  animation: vote-dash 0.5s linear infinite;
}

/* Player speaking indicator */
@keyframes speaking-pulse {
  0%, 100% { box-shadow: 0 0 0 0 rgba(139, 92, 246, 0.4); }
  50% { box-shadow: 0 0 0 8px rgba(139, 92, 246, 0); }
}

.speaking {
  animation: speaking-pulse 1.5s ease-in-out infinite;
}
</style>
