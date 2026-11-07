#define INB 16 // 定义电机B端口
#define INA 17 // 定义电机A端口
unsigned char serialinData[9] = {}; // 从串口读取的数据
//udp通讯配置-----------------------------------------
#include <WiFi.h>  
#include <WiFiUdp.h>  
const char* ssid = "shapan";    // WiFi ssid
const char* password = "1029384756";   //WiFi password 
IPAddress staticIP(192, 168, 10, 81);  // 静态IP配置  
IPAddress gateway(192, 168, 10, 1);  // 静态网关
IPAddress subnet(255, 255, 255, 0);  // 静态子网掩码 
IPAddress dns(8, 8, 8, 8);   // 静态dns
IPAddress ComputerIP(192, 168, 10, 255);   // 返回ip
unsigned int localUdpPort = 8008;  // 本地UDP端口  
WiFiUDP udp;       //注册udp


void setup(void) {
   Serial.begin(115200);   //串口初始化

       // 设置静态IP  
     WiFi.config(staticIP, gateway, subnet,dns);  
     WiFi.begin(ssid, password);  
    while (WiFi.status() != WL_CONNECTED) {  
    delay(500);  
    Serial.print(".");  
  }  
  Serial.println("");  
  Serial.println("WiFi connected");  
  Serial.print("IP address: ");  
  Serial.println(WiFi.localIP());  
  udp.begin(localUdpPort);  

  analogWrite(INA, 0); // 设置电机A端口为高电平，pwm调速范围（0-255）
   analogWrite(INB, 0);    // 设置电机B端口为低电平
}

void loop(void) {

  int packetSize = udp.parsePacket();  
  if (packetSize) {  
    char packetBuffer[255];  // 缓冲区用于存储接收到的数据  
    int len = udp.read(packetBuffer, 255);  
    if (len > 0) {  
      packetBuffer[len] = 0;  
      Serial.print("Received UDP packet: ");  
      Serial.println(packetBuffer);  
  
      Serial.print(" from ");  
      if(len==9)
      {
         for (int i = 0; i < len; i++) {  
        Serial.print(packetBuffer[i], DEC);  
        serialinData[i]=packetBuffer[i];
      }
      datas();
     

      }
     
    }  
  } 
}

// 下面是接收部分

#define DATA_FIRST 0xAA     //帧头
#define DATA_SECOND 0x01   //地址码
#define DATA_LAST 0xBB     //帧尾
//AA   01    01     FF     00   00     00    00    BB
//头  地址   功能   转速    无   无      无    无    尾



void datas()
{
   
           if (serialinData[0] != DATA_FIRST)  //头
        {
            // 未收到合理的起始字节         
            return;
        }
        if (serialinData[1] != DATA_SECOND)  //地址
        {
            // 未收到合理的第二字节
            return;
        }
        if (serialinData[8] != DATA_LAST)   //尾
        {
            // 未收到合理的结束字节
            return;
        }

         analogWrite(INA, serialinData[3]); // 设置电机A端口为高电平，pwm调速范围（0-255）
            analogWrite(INB, 0);    // 设置电机B端口为低电平

            // 返回数据
           udp.beginPacket(ComputerIP,8009);
            udp.write(reinterpret_cast<const uint8_t*>(serialinData),9);//把数据写入发送缓冲区
            udp.endPacket();//发送数据  
    
}

