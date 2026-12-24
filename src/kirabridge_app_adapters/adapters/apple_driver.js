// Fixed driver. The only input is one JSON argument; no part of it is evaluated as code.

// Our own code, outside the range Apple events use.
const AMBIGUOUS = 100001

// A reference by name or position may resolve to another object of the same name, such as
// one of the user's documents. Reading it sends no event.
function ambiguous(specifier) {
  return /\.(byName|at)\(/.test(Automation.getDisplayString(specifier))
}

// The ids of a reference made of ids only, read from its text: no event, and it also covers
// objects such as calendars that refuse to answer id().
function idChain(specifier) {
  const text = Automation.getDisplayString(specifier)
  const step = /^\.(\w+)\.byId\(("(?:[^"\\]|\\.)*")\)/
  let rest = text.replace(/^Application\("(?:[^"\\]|\\.)*"\)/, '')
  const chain = []
  while (rest.length) {
    const found = rest.match(step)
    if (!found) return null
    chain.push([found[1], JSON.parse(found[2])])
    rest = rest.slice(found[0].length)
  }
  return chain.length ? chain : null
}

function run(argv) {
  if (argv[0] !== '--serve') return handle(JSON.parse(argv[0]))
  ObjC.import('Foundation')
  const input = $.NSFileHandle.fileHandleWithStandardInput
  const output = $.NSFileHandle.fileHandleWithStandardOutput
  let buffer = ''
  for (;;) {
    const data = input.availableData
    // length arrives as a string; comparing it strictly with 0 would spin at end of input.
    if (Number(data.length) === 0) return
    buffer += $.NSString.alloc.initWithDataEncoding(data, $.NSUTF8StringEncoding).js
    let end
    while ((end = buffer.indexOf('\n')) >= 0) {
      const line = buffer.slice(0, end)
      buffer = buffer.slice(end + 1)
      const answer = handle(JSON.parse(line)) + '\n'
      output.writeData($(answer).dataUsingEncoding($.NSUTF8StringEncoding))
    }
  }
}

function handle(q) {
  let phase = 'resolve'
  const reply = v => JSON.stringify(v)
  const fail = (code, error) => reply({ok: false, phase: phase, code: code, error: error})
  try {
    const app = Application(q.bundle_id)
    if (q.verb === 'launch') {
      phase = 'act'
      app.launch()
      return reply({ok: true, value: null})
    }
    if (!app.running()) return fail(-600, 'app is not running')

    const walk = path => {
      const parts = path.split('/').filter(x => x)
      let folder = app.startupDisk
      for (const part of parts.slice(0, -1)) folder = folder.folders.byName(part)
      return folder.items.byName(parts[parts.length - 1])
    }
    const resolve = steps => steps.reduce((at, s) => {
      if (s.path !== undefined) return walk(s.path)
      if (s.property !== undefined) return at[s.property]
      const elements = at[s.element]
      if (s.id !== undefined) return elements.byId(s.id)
      if (s.name !== undefined) {
        // System Events takes a POSIX path as name; no two objects share a path, and no
        // file name can contain a slash.
        if (q.bundle_id === 'com.apple.systemevents' && s.name.startsWith('/')) {
          return elements.byName(s.name)
        }
        // byName silently takes the first match; two of a name must stop the call.
        // If the names cannot be read, the error stops the call: uniqueness is unproven.
        const names = elements.name()
        const same = names.filter(n => n === s.name).length
        if (same > 1) throw {errorNumber: AMBIGUOUS, message: same + ' objects named ' + s.name}
        return elements.byName(s.name)
      }
      return elements.at(s.index)
    }, app)
    const decode = v => {
      if (Array.isArray(v)) return v.map(decode)
      if (v === null || typeof v !== 'object') return v
      if (v.$path !== undefined) return Path(v.$path)
      if (v.$date !== undefined) return new Date(v.$date)
      if (v.$object !== undefined) {
        const object = resolve(v.$object)
        // A command on a missing object must end here, before anything is sent.
        if (phase === 'resolve' && v.$object.length && !present(object, v.$object)) {
          throw {errorNumber: -1728, message: 'no such object'}
        }
        return object
      }
      return Object.fromEntries(Object.entries(v).map(([k, x]) => [k, decode(x)]))
    }
    // After an action the result must identify what was acted on, or say that it cannot.
    const acted = ['make', 'duplicate', 'move', 'command'].includes(q.verb)
    const plain = (v, depth) => {
      if (v === null || v === undefined) return null
      if (v instanceof Date) return v.toISOString()
      if (depth > 3) return String(v)
      if (Array.isArray(v)) return v.slice(0, 500).map(x => plain(x, depth + 1))
      if (typeof v === 'function') {
        const chain = idChain(v)
        if (chain) return {id: chain[chain.length - 1][1], chain: chain}
        if (acted && ambiguous(v)) {
          return {reference: Automation.getDisplayString(v), stable: false}
        }
        try { return {id: plain(v.id(), depth + 1)} } catch (e) {}
        // Some references (a Photos parent) do not answer id() but end in one.
        const last = Automation.getDisplayString(v).match(/\.byId\(("(?:[^"\\]|\\.)*")\)$/)
        if (last) return {id: JSON.parse(last[1])}
        try { return {name: plain(v.name(), depth + 1)} } catch (e) {}
        return {specifier: true}
      }
      if (typeof v === 'object') {
        return Object.fromEntries(Object.entries(v).map(([k, x]) => [k, plain(x, depth + 1)]))
      }
      return v
    }

    // Photos says that an album with an unknown id exists, so the id has to answer too.
    const present = (specifier, steps) => {
      if (!specifier.exists()) return false
      const last = (steps || [])[(steps || []).length - 1]
      if (q.bundle_id !== 'com.apple.Photos' || !last || last.id === undefined) return true
      try { return specifier.id() === last.id } catch (e) { return false }
    }
    const target = resolve(q.object || [])
    if (q.verb === 'exists') return reply({ok: true, value: present(target, q.object)})
    if ((q.object || []).length && !present(target, q.object)) return fail(-1728, 'no such object')
    const destination = q.to ? resolve(q.to) : undefined
    if (q.to && q.to.length && !present(destination, q.to)) {
      return fail(-1728, 'no such destination')
    }
    const argument = q.direct === undefined ? undefined : decode(q.direct)
    const args = q.args === undefined ? undefined : decode(q.args)
    const value = q.value === undefined ? undefined : decode(q.value)
    let out = null

    phase = 'act'
    if (q.verb === 'get') out = target[q.property]()
    else if (q.verb === 'count') out = target[q.element].length
    else if (q.verb === 'list') {
      const elements = target[q.element]
      const count = Math.min(elements.length, q.limit)
      // Under a container addressed by ids, give each element a reference that lasts.
      const base = (q.object || []).length ? idChain(target) : []
      let ids = null
      if (base && count) {
        try { ids = elements.id() } catch (e) {
          try { ids = elements.uid() } catch (e2) {}
        }
      }
      out = []
      for (let i = 0; i < count; i++) {
        out.push(ids ? {id: ids[i], chain: base.concat([[q.element, ids[i]]])}
                     : plain(elements.at(i), 0))
      }
      return reply({ok: true, value: out})
    } else if (q.verb === 'set') target[q.property] = value
    else if (q.verb === 'make') {
      const spec = {new: q.class}
      if (destination !== undefined) spec.at = destination
      if (q.properties) spec.withProperties = decode(q.properties)
      // Photos ignores a name among the properties; its make command takes "named".
      if (q.bundle_id === 'com.apple.Photos' && spec.withProperties
          && spec.withProperties.name !== undefined) {
        spec.named = spec.withProperties.name
        delete spec.withProperties.name
        if (!Object.keys(spec.withProperties).length) delete spec.withProperties
      }
      // Contacts answers with a position ("the first email"), which may be an older one.
      // Comparing the ids before and after names the new object without guessing.
      const owner = q.bundle_id === 'com.apple.AddressBook' && destination !== undefined
          && q.element ? idChain(destination) : null
      const ids = () => destination[q.element].id()
      const before = owner ? ids() : null
      out = app.make(spec)
      if (owner && typeof out === 'function' && !idChain(out)) {
        let fresh = []
        try { fresh = ids().filter(id => before.indexOf(id) < 0) } catch (e) {}
        if (fresh.length === 1) {
          const chain = owner.concat([[q.element, fresh[0]]])
          return reply({ok: true, value: {id: fresh[0], chain: chain}})
        }
      }
    } else if (q.verb === 'delete') app.delete(target)
    else if (q.verb === 'duplicate') {
      out = app.duplicate(target, destination === undefined ? {} : {to: destination})
    } else if (q.verb === 'move') out = app.move(target, {to: destination})
    else if (q.verb === 'command') {
      if (argument !== undefined) out = app[q.command](argument, args || {})
      else if (args) out = app[q.command](args)
      else out = app[q.command]()
    } else return fail(0, 'unsupported verb')
    return reply({ok: true, value: plain(out, 0)})
  } catch (e) {
    return fail(e.errorNumber || 0, String(e.message))
  }
}
