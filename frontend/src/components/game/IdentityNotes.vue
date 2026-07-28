<script setup>
defineProps({
  myRole: {
    type: Object,
    required: true,
  },
})

const pad2 = n => String(n).padStart(2, '0')
</script>

<template>
  <div class="id-notes">
    <div v-if="myRole.wolf_peers && myRole.wolf_peers.length" class="idn-row">
      狼阵队友:<span v-for="seat in myRole.wolf_peers" :key="`wp-${seat}`" class="idn-chip is-wolf">座 {{ pad2(seat) }}</span>
    </div>
    <div v-if="myRole.lover" class="idn-row">
      情侣:<span class="idn-chip is-gold">座 {{ pad2(myRole.lover) }}</span>
      <template v-if="myRole.lover_role"> · {{ myRole.lover_role }}</template>
      · 共生共死
    </div>
    <div v-else-if="myRole.lover_hidden" class="idn-row">
      情侣:已相认 · 对方座位按本局规则隐藏 · 共生共死
    </div>
    <div v-if="myRole.mason_peers && myRole.mason_peers.length" class="idn-row">
      共济会兄弟:<span v-for="seat in myRole.mason_peers" :key="`mp-${seat}`" class="idn-chip is-good">座 {{ pad2(seat) }}</span>
    </div>
    <div v-if="myRole.role === '野孩子'" class="idn-row">
      <template v-if="myRole.wild_child_awakened">已 转 狼 · 榜样已亡</template>
      <template v-else-if="myRole.wild_child_model">
        榜样:<span class="idn-chip is-gold">座 {{ pad2(myRole.wild_child_model) }}</span> · 榜样死则转狼
      </template>
      <template v-else>首夜请选一名榜样</template>
    </div>

    <div v-if="myRole.role === '女巫'" class="idn-row">
      解药 {{ myRole.has_heal ? '尚存' : '已用' }} · 毒药 {{ myRole.has_poison ? '尚存' : '已用' }}
    </div>
    <div v-if="myRole.role === '预言家' && myRole.seer_results" class="idn-row">
      查验:<span v-for="(result, seat) in myRole.seer_results" :key="seat" class="idn-chip" :class="result === '狼人' ? 'is-wolf' : 'is-good'">{{ seat }} · {{ result }}</span>
    </div>
    <div v-if="myRole.role === '狐狸'" class="idn-row">
      嗅探 {{ myRole.fox_power_active ? '可用' : '已失效' }}
      <template v-if="myRole.fox_checks && Object.keys(myRole.fox_checks).length">
        ·<span v-for="(result, seat) in myRole.fox_checks" :key="seat" class="idn-chip" :class="result === '有狼人' ? 'is-wolf' : 'is-good'">绕 {{ seat }} · {{ result }}</span>
      </template>
    </div>
    <div v-if="myRole.role === '天使'" class="idn-row">开局胜利条件 {{ myRole.angel_active ? '仍可触发' : '已失效' }}</div>
    <div v-if="myRole.role === '长老'" class="idn-row">剩余生命层数 {{ myRole.elder_lives ?? 0 }}</div>
    <div v-if="myRole.role === '狼王'" class="idn-row">被票出 / 被刀 / 被枪可开枪;被毒或作为最后一狼不可</div>
    <div v-if="myRole.role === '白狼王'" class="idn-row">
      {{ myRole.white_wolf_exploded ? '已自爆' : '可自爆(仅白天发言时,带走一人并提前入夜)' }}
    </div>
    <div v-if="myRole.role === '狼美人'" class="idn-row">
      上次魅惑 {{ myRole.charm_target ? `座 ${myRole.charm_target}` : '无' }} · 不可连选同人
    </div>
    <div v-if="myRole.role === '守卫' && myRole.last_guard_target" class="idn-row">
      上夜守 <span class="idn-chip is-good">座 {{ pad2(myRole.last_guard_target) }}</span> · 今夜不可再守
    </div>
    <div v-if="myRole.role === '受祝福者'" class="idn-row">
      庇护 {{ myRole.blessed_shield_active ? '仍存 · 首夜免死' : '已消耗' }}
    </div>
    <div v-if="myRole.role === '被诅咒者'" class="idn-row">
      {{ myRole.cursed_turned ? '已 转 狼 · 现属狼阵' : '未被咬 · 仍属好人' }}
    </div>
    <div v-if="myRole.role === '白痴'" class="idn-row">
      {{ myRole.idiot_flipped ? '已 翻 牌 · 免于放逐但从此哑票' : '未翻牌 · 有投票权' }}
    </div>
  </div>
</template>

<style scoped>
.id-notes { margin-top: var(--space-4); display: flex; flex-direction: column; gap: var(--space-2); }
.idn-row {
  font-family: var(--font-sans);
  font-size: var(--text-sm);
  line-height: var(--leading-relaxed);
  color: var(--color-text-2);
}
.idn-chip {
  display: inline-block;
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-sm);
  padding: 1px 6px;
  margin: 0 2px;
  background: var(--color-surface-2);
}
.idn-chip.is-wolf { color: var(--color-blood-hover); }
.idn-chip.is-good { color: var(--color-text-2); }
.idn-chip.is-gold { color: var(--color-gold); }
</style>
