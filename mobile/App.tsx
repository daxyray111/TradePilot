import { useCallback, useEffect, useState } from 'react'
import { Alert, Pressable, RefreshControl, SafeAreaView, ScrollView, StyleSheet, Text, TextInput, View } from 'react-native'
import { StatusBar } from 'expo-status-bar'
import { api, login, logout, refresh } from './api'

const Button = ({ title, onPress }: { title: string; onPress: () => void }) =>
  <Pressable accessibilityRole="button" style={s.button} onPress={onPress}><Text style={s.buttonText}>{title}</Text></Pressable>
const fail = (e: Error) => Alert.alert('Not done', e.message)

function Login({ done }: { done: () => void }) {
  const [email, setEmail] = useState(''), [password, setPassword] = useState(''), [otp, setOtp] = useState('')
  return <View style={s.page}>
    <Text style={s.title}>TradePilot AI</Text>
    <TextInput style={s.input} placeholder="Email" placeholderTextColor={mist} autoCapitalize="none" keyboardType="email-address" value={email} onChangeText={setEmail} />
    <TextInput style={s.input} placeholder="Password" placeholderTextColor={mist} secureTextEntry value={password} onChangeText={setPassword} />
    <TextInput style={s.input} placeholder="Two-factor code, if enabled" placeholderTextColor={mist} keyboardType="number-pad" value={otp} onChangeText={setOtp} />
    <Button title="Log in" onPress={() => login(email.trim(), password, otp).then(done, fail)} />
  </View>
}

function Home({ out }: { out: () => void }) {
  const [data, setData] = useState<any>({})
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const load = useCallback(async () => {
    const paths = { portfolio: '/portfolio', risk: '/risk/profile', alerts: '/notifications', proposals: '/proposals' }
    const results = await Promise.allSettled(Object.values(paths).map(p => api(p)))
    // a failed request leaves that section empty rather than showing old figures
    setData(Object.fromEntries(Object.keys(paths).map((k, i) => { const r = results[i]; return [k, r.status === 'fulfilled' ? r.value : null] })))
    const bad = results.find(r => r.status === 'rejected')
    setError(bad ? (bad as PromiseRejectedResult).reason.message : '')
  }, [])
  useEffect(() => { load(); const t = setInterval(load, 15000); return () => clearInterval(t) }, [load])
  const send = (path: string, body?: unknown) => api(path, body, 'POST').then(load, fail)
  const kill = (active: boolean) => Alert.alert(active ? 'Stop all buying?' : 'Allow buying again?',
    active ? 'Pending buys are cancelled. Stop-losses stay.' : '', [
      { text: 'Cancel', style: 'cancel' }, { text: 'Confirm', onPress: () => send('/risk/kill-switch', { active }) }])
  const { portfolio: p, risk, alerts, proposals } = data

  return <ScrollView contentContainerStyle={s.page}
    refreshControl={<RefreshControl refreshing={busy} onRefresh={() => { setBusy(true); load().finally(() => setBusy(false)) }} />}>
    <Text style={s.title}>Paper account</Text>
    {!!error && <Text style={s.text}>{error}</Text>}
    {p ? <View style={s.card}>
      {['equity', 'cash', 'invested', 'unrealized', 'realized'].map(k => <Text key={k} style={s.text}>{k}: {Number(p[k]).toFixed(2)}</Text>)}
      {p.positions.map((x: any) => <Text key={x.symbol} style={s.text}>{x.symbol}: {Number(x.quantity)} ({Number(x.unrealized).toFixed(2)})</Text>)}
    </View> : <Text style={s.mist}>Portfolio unavailable</Text>}
    <Text style={s.text}>Kill switch: {risk ? (risk.kill_switch ? 'ON' : 'off') : 'unknown'}</Text>
    <Button title="Stop all buying" onPress={() => kill(true)} />
    {risk?.kill_switch && <Button title="Allow buying" onPress={() => kill(false)} />}
    {proposals?.filter((x: any) => x.status === 'pending').map((x: any) => <View key={x.id} style={s.card}>
      <Text style={s.text}>{x.strategy}: {x.side} {x.symbol}</Text>
      <Button title="Approve" onPress={() => send(`/proposals/${x.id}/approve`)} />
      <Button title="Decline" onPress={() => send(`/proposals/${x.id}/decline`)} />
    </View>)}
    <Text style={s.title}>Alerts{alerts?.unread ? ` (${alerts.unread})` : ''}</Text>
    {!!alerts?.unread && <Button title="Mark all as read" onPress={() => send('/notifications/read')} />}
    {alerts?.items.slice(0, 20).map((n: any) => <Text key={n.id} style={n.read ? s.mist : s.text}>{n.message}</Text>)}
    <Button title="Log out" onPress={() => logout().then(out, fail)} />
  </ScrollView>
}

export default function App() {
  const [state, setState] = useState<'loading' | 'in' | 'out'>('loading')
  useEffect(() => { refresh().then(ok => setState(ok ? 'in' : 'out'), () => setState('out')) }, [])
  return <SafeAreaView style={s.root}><StatusBar style="light" />
    {state === 'loading' ? <Text style={s.text}>Loading…</Text>
      : state === 'in' ? <Home out={() => setState('out')} /> : <Login done={() => setState('in')} />}
  </SafeAreaView>
}

const mist = '#93a4bd'
const s = StyleSheet.create({
  root: { flex: 1, backgroundColor: '#0a1428' }, page: { padding: 16, paddingTop: 48, gap: 12 },
  title: { color: '#fff', fontSize: 22, fontWeight: '600' }, text: { color: '#e6edf7' }, mist: { color: mist },
  card: { backgroundColor: '#12203c', borderRadius: 8, padding: 12, gap: 8 },
  input: { borderWidth: 1, borderColor: '#2a3b5c', borderRadius: 8, padding: 12, color: '#fff' },
  button: { backgroundColor: '#10b981', borderRadius: 8, padding: 12, alignItems: 'center' },
  buttonText: { color: '#04130d', fontWeight: '600' },
})
