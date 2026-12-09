# B+ tree bonus test for keyword index.
# Run inside NexOS shell with: rscr /bptree_test.sh
#
# Coverage:
# 1. basic indexed query correctness
# 2. leaf split
# 3. internal-node split
# 4. root split / tree height growth
# 5. index update after keyword clear and file delete

touch /bt_a
touch /bt_b
touch /bt_c

kwset /bt_a alpha beta
kwset /bt_b alpha gamma
kwset /bt_c beta gamma

echo ==== query alpha beta ====
query alpha beta
echo ==== query -b alpha beta ====
query -b alpha beta

# Insert 133 distinct keywords in a shuffled order.
# Together with alpha/beta/gamma above, total distinct keys = 136.
# With max 15 keys per node, this is enough to trigger:
# - leaf splits
# - internal-node splits
# - root split / tree height increase
# The shuffled order avoids only testing the rightmost insertion path.
touch /bt067
kwset /bt067 k067
touch /bt001
kwset /bt001 k001
touch /bt133
kwset /bt133 k133
touch /bt002
kwset /bt002 k002
touch /bt132
kwset /bt132 k132
touch /bt003
kwset /bt003 k003
touch /bt131
kwset /bt131 k131
touch /bt004
kwset /bt004 k004
touch /bt130
kwset /bt130 k130
touch /bt005
kwset /bt005 k005
touch /bt129
kwset /bt129 k129
touch /bt006
kwset /bt006 k006
touch /bt128
kwset /bt128 k128
touch /bt007
kwset /bt007 k007
touch /bt127
kwset /bt127 k127
touch /bt008
kwset /bt008 k008
touch /bt126
kwset /bt126 k126
touch /bt009
kwset /bt009 k009
touch /bt125
kwset /bt125 k125
touch /bt010
kwset /bt010 k010
touch /bt124
kwset /bt124 k124
touch /bt011
kwset /bt011 k011
touch /bt123
kwset /bt123 k123
touch /bt012
kwset /bt012 k012
touch /bt122
kwset /bt122 k122
touch /bt013
kwset /bt013 k013
touch /bt121
kwset /bt121 k121
touch /bt014
kwset /bt014 k014
touch /bt120
kwset /bt120 k120
touch /bt015
kwset /bt015 k015
touch /bt119
kwset /bt119 k119
touch /bt016
kwset /bt016 k016
touch /bt118
kwset /bt118 k118
touch /bt017
kwset /bt017 k017
touch /bt117
kwset /bt117 k117
touch /bt018
kwset /bt018 k018
touch /bt116
kwset /bt116 k116
touch /bt019
kwset /bt019 k019
touch /bt115
kwset /bt115 k115
touch /bt020
kwset /bt020 k020
touch /bt114
kwset /bt114 k114
touch /bt021
kwset /bt021 k021
touch /bt113
kwset /bt113 k113
touch /bt022
kwset /bt022 k022
touch /bt112
kwset /bt112 k112
touch /bt023
kwset /bt023 k023
touch /bt111
kwset /bt111 k111
touch /bt024
kwset /bt024 k024
touch /bt110
kwset /bt110 k110
touch /bt025
kwset /bt025 k025
touch /bt109
kwset /bt109 k109
touch /bt026
kwset /bt026 k026
touch /bt108
kwset /bt108 k108
touch /bt027
kwset /bt027 k027
touch /bt107
kwset /bt107 k107
touch /bt028
kwset /bt028 k028
touch /bt106
kwset /bt106 k106
touch /bt029
kwset /bt029 k029
touch /bt105
kwset /bt105 k105
touch /bt030
kwset /bt030 k030
touch /bt104
kwset /bt104 k104
touch /bt031
kwset /bt031 k031
touch /bt103
kwset /bt103 k103
touch /bt032
kwset /bt032 k032
touch /bt102
kwset /bt102 k102
touch /bt033
kwset /bt033 k033
touch /bt101
kwset /bt101 k101
touch /bt034
kwset /bt034 k034
touch /bt100
kwset /bt100 k100
touch /bt035
kwset /bt035 k035
touch /bt099
kwset /bt099 k099
touch /bt036
kwset /bt036 k036
touch /bt098
kwset /bt098 k098
touch /bt037
kwset /bt037 k037
touch /bt097
kwset /bt097 k097
touch /bt038
kwset /bt038 k038
touch /bt096
kwset /bt096 k096
touch /bt039
kwset /bt039 k039
touch /bt095
kwset /bt095 k095
touch /bt040
kwset /bt040 k040
touch /bt094
kwset /bt094 k094
touch /bt041
kwset /bt041 k041
touch /bt093
kwset /bt093 k093
touch /bt042
kwset /bt042 k042
touch /bt092
kwset /bt092 k092
touch /bt043
kwset /bt043 k043
touch /bt091
kwset /bt091 k091
touch /bt044
kwset /bt044 k044
touch /bt090
kwset /bt090 k090
touch /bt045
kwset /bt045 k045
touch /bt089
kwset /bt089 k089
touch /bt046
kwset /bt046 k046
touch /bt088
kwset /bt088 k088
touch /bt047
kwset /bt047 k047
touch /bt087
kwset /bt087 k087
touch /bt048
kwset /bt048 k048
touch /bt086
kwset /bt086 k086
touch /bt049
kwset /bt049 k049
touch /bt085
kwset /bt085 k085
touch /bt050
kwset /bt050 k050
touch /bt084
kwset /bt084 k084
touch /bt051
kwset /bt051 k051
touch /bt083
kwset /bt083 k083
touch /bt052
kwset /bt052 k052
touch /bt082
kwset /bt082 k082
touch /bt053
kwset /bt053 k053
touch /bt081
kwset /bt081 k081
touch /bt054
kwset /bt054 k054
touch /bt080
kwset /bt080 k080
touch /bt055
kwset /bt055 k055
touch /bt079
kwset /bt079 k079
touch /bt056
kwset /bt056 k056
touch /bt078
kwset /bt078 k078
touch /bt057
kwset /bt057 k057
touch /bt077
kwset /bt077 k077
touch /bt058
kwset /bt058 k058
touch /bt076
kwset /bt076 k076
touch /bt059
kwset /bt059 k059
touch /bt075
kwset /bt075 k075
touch /bt060
kwset /bt060 k060
touch /bt074
kwset /bt074 k074
touch /bt061
kwset /bt061 k061
touch /bt073
kwset /bt073 k073
touch /bt062
kwset /bt062 k062
touch /bt072
kwset /bt072 k072
touch /bt063
kwset /bt063 k063
touch /bt071
kwset /bt071 k071
touch /bt064
kwset /bt064 k064
touch /bt070
kwset /bt070 k070
touch /bt065
kwset /bt065 k065
touch /bt069
kwset /bt069 k069
touch /bt066
kwset /bt066 k066
touch /bt068
kwset /bt068 k068

echo ==== query k001 ====
query k001
echo ==== query -b k001 ====
query -b k001

echo ==== query k064 ====
query k064
echo ==== query -b k064 ====
query -b k064

echo ==== query k133 ====
query k133
echo ==== query -b k133 ====
query -b k133

kwset /bt_b ""
echo ==== query -b alpha after clear bt_b ====
query -b alpha

rm /bt_a
echo ==== query -b beta after removing bt_a ====
query -b beta

echo BPTREE_TEST_DONE
